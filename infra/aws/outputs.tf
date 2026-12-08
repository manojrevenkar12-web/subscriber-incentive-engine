output "lake_bucket" {
  value = aws_s3_bucket.lake.bucket
}

output "msk_cluster_arn" {
  value = aws_msk_serverless_cluster.events.arn
}

output "scorer_service" {
  value = aws_ecs_service.scorer.name
}
