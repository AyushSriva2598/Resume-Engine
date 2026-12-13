output "ci_role_arn" {
  description = "IAM role ARN for GitHub Actions to assume via OIDC (deploy)"
  value       = aws_iam_role.github_actions.arn
}

output "ci_plan_role_arn" {
  description = "IAM role ARN for GitHub Actions to assume via OIDC (read-only plan)"
  value       = aws_iam_role.github_actions_plan.arn
}
