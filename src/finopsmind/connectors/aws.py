"""AWS connector: Cost Explorer for spend, EC2 and CloudWatch for utilisation.

Read only. Needs an IAM role with ce:GetCostAndUsage, ec2:Describe*, cloudwatch:GetMetricStatistics.
"""

from __future__ import annotations

from datetime import date

from ..models import CostRecord, Provider, Resource


class AwsConnector:
    name = "aws"

    def __init__(self, region: str = "eu-west-2"):
        import boto3  # optional dependency: pip install finopsmind[aws]

        self.ce = boto3.client("ce", region_name="us-east-1")
        self.ec2 = boto3.client("ec2", region_name=region)
        self.region = region

    def fetch_resources(self) -> list[Resource]:
        out: list[Resource] = []
        for page in self.ec2.get_paginator("describe_instances").paginate():
            for res in page["Reservations"]:
                for i in res["Instances"]:
                    tags = {t["Key"].lower(): t["Value"] for t in i.get("Tags", [])}
                    out.append(
                        Resource(
                            id=i["InstanceId"],
                            provider=Provider.AWS,
                            service="ec2",
                            name=tags.get("name", i["InstanceId"]),
                            region=self.region,
                            environment=tags.get("environment", "unknown"),
                            application=tags.get("application"),
                            tags=tags,
                            size=i["InstanceType"],
                        )
                    )
        # TODO: CloudWatch CPUUtilization to fill avg_cpu_pct; EBS volumes; S3 access metrics.
        return out

    def fetch_costs(self, start: date, end: date) -> list[CostRecord]:
        resp = self.ce.get_cost_and_usage_with_resources(
            TimePeriod={"Start": start.isoformat(), "End": end.isoformat()},
            Granularity="DAILY",
            Metrics=["UnblendedCost"],
            GroupBy=[{"Type": "DIMENSION", "Key": "RESOURCE_ID"}],
            Filter={"Dimensions": {"Key": "SERVICE", "Values": ["Amazon Elastic Compute Cloud - Compute"]}},
        )
        out: list[CostRecord] = []
        for day in resp["ResultsByTime"]:
            for g in day["Groups"]:
                out.append(
                    CostRecord(
                        resource_id=g["Keys"][0],
                        day=date.fromisoformat(day["TimePeriod"]["Start"]),
                        amount=float(g["Metrics"]["UnblendedCost"]["Amount"]),
                        currency=g["Metrics"]["UnblendedCost"]["Unit"],
                    )
                )
        return out
