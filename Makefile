.PHONY: help venv bootstrap pause-scaling resume-scaling init plan apply destroy outputs build build-parser build-scorer login push push-parser push-scorer \
        test test-parser test-scorer lint generate seed upload upload-bulk poison results load-test cleanup status

# ---------- Config (override on the command line: make push TAG=v2) ----------
AWS_REGION   ?= us-east-1
TAG          ?= v1
ACCOUNT_ID    = $(shell aws sts get-caller-identity --query Account --output text)
ECR_REGISTRY ?= $(ACCOUNT_ID).dkr.ecr.$(AWS_REGION).amazonaws.com
PY           ?= python3

help:
	@echo "RecruitFlow — common targets"
	@echo "  make apply push TAG=v1   deploy infra, build + push images"
	@echo "  make outputs seed        write terraform-outputs.json, seed the job description"
	@echo "  make upload              Act 2: upload the 10 demo resumes"
	@echo "  make results             ranked candidate list"
	@echo "  make load-test COUNT=50  Act 3 / 5: load test with latency report"
	@echo "  make cleanup             reset everything before a demo"

venv:
	$(PY) -m venv .venv && .venv/bin/pip install -r scripts/requirements-dev.txt pytest flake8

# ---------- Terraform ----------
STATE_BUCKET = recruitflow-tf-state-$(ACCOUNT_ID)
LOCK_TABLE   = recruitflow-tf-lock

# One-time: S3 state bucket (versioned, encrypted) + DynamoDB lock table. Safe to re-run.
bootstrap:
	@aws s3api head-bucket --bucket $(STATE_BUCKET) 2>/dev/null || ( \
	  aws s3api create-bucket --bucket $(STATE_BUCKET) --region $(AWS_REGION) \
	    $(if $(filter us-east-1,$(AWS_REGION)),,--create-bucket-configuration LocationConstraint=$(AWS_REGION)) && \
	  aws s3api put-bucket-versioning --bucket $(STATE_BUCKET) --versioning-configuration Status=Enabled && \
	  aws s3api put-bucket-encryption --bucket $(STATE_BUCKET) --server-side-encryption-configuration \
	    '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}' && \
	  aws s3api put-public-access-block --bucket $(STATE_BUCKET) --public-access-block-configuration \
	    BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true )
	@aws dynamodb describe-table --table-name $(LOCK_TABLE) --region $(AWS_REGION) >/dev/null 2>&1 || \
	  aws dynamodb create-table --table-name $(LOCK_TABLE) --region $(AWS_REGION) \
	    --attribute-definitions AttributeName=LockID,AttributeType=S --key-schema AttributeName=LockID,KeyType=HASH \
	    --billing-mode PAY_PER_REQUEST
	@echo "state backend ready: s3://$(STATE_BUCKET) + table $(LOCK_TABLE)"

init: bootstrap
	cd terraform && terraform init -reconfigure \
	  -backend-config="bucket=$(STATE_BUCKET)" -backend-config="key=recruitflow/terraform.tfstate" \
	  -backend-config="region=$(AWS_REGION)" -backend-config="dynamodb_table=$(LOCK_TABLE)" -backend-config="encrypt=true"

plan:
	cd terraform && terraform plan

apply:
	cd terraform && terraform apply -auto-approve -var image_tag=$(TAG)
	$(MAKE) outputs

destroy:
	cd terraform && terraform destroy -auto-approve

outputs:
	cd terraform && terraform output -json > ../terraform-outputs.json

# ---------- Docker (local image names: recruitflow/parser, recruitflow/scorer) ----------
build: build-parser build-scorer

build-parser:
	docker build -t recruitflow/parser:$(TAG) services/parser

build-scorer:
	docker build -t recruitflow/scorer:$(TAG) services/scorer

login:
	aws ecr get-login-password --region $(AWS_REGION) | docker login --username AWS --password-stdin $(ECR_REGISTRY)

# ECR repositories are IMMUTABLE: every push needs a new TAG (CI uses the commit SHA)
push-parser: build-parser login
	docker tag recruitflow/parser:$(TAG) $(ECR_REGISTRY)/recruitflow/parser:$(TAG)
	docker push $(ECR_REGISTRY)/recruitflow/parser:$(TAG)

push-scorer: build-scorer login
	docker tag recruitflow/scorer:$(TAG) $(ECR_REGISTRY)/recruitflow/scorer:$(TAG)
	docker push $(ECR_REGISTRY)/recruitflow/scorer:$(TAG)

push: push-parser push-scorer

# ---------- Testing ----------
test: test-parser test-scorer

test-parser:
	cd services/parser && $(PY) -m pytest tests/ -v

test-scorer:
	cd services/scorer && $(PY) -m pytest tests/ -v

lint:
	flake8 services/ scripts/ --max-line-length 120 --exclude __pycache__

# ---------- Demo ----------
COUNT ?= 50

generate:           ## (re)build test-resumes/ and bulk-resumes/ from resume-sources/
	$(PY) scripts/generate_resumes.py

seed:
	$(PY) scripts/seed_jd.py

upload:             ## Act 2: the 10 demo resumes (PDF + DOCX)
	$(PY) scripts/upload_resumes.py --dir test-resumes

upload-bulk:        ## Act 3: the 50-resume bulk set
	$(PY) scripts/upload_resumes.py --dir bulk-resumes

poison:             ## Act 4 / crash test 3: corrupted PDF
	$(PY) scripts/upload_resumes.py --dir poison

results:
	$(PY) scripts/show_results.py

load-test:
	$(PY) scripts/load_test.py --count $(COUNT)

pause-scaling:      ## Act 4 / crash test 2: stop autoscaling from undoing your manual desired-count 0
	scripts/scaling.sh pause

resume-scaling:
	scripts/scaling.sh resume

cleanup:            ## Pre-demo reset: ECS -> 0, empty buckets/table, purge queues + DLQs
	$(PY) scripts/cleanup.py
	-scripts/scaling.sh resume

