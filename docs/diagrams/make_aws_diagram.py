"""AWS reference style deployment diagram for FinOpsMind (Bedrock, secrets account, endpoints)."""
import sys

import cairosvg

W, H = 1640, 940
INK, MUTED = "#232F3E", "#545B64"
GREEN, BLUE, ORANGE, TEAL, RED, PURPLE, GREY = "#248814", "#147EBA", "#ED7100", "#01A88D", "#DD344C", "#3B48CC", "#7D8998"
out = []


def rect(x, y, w, h, stroke, fill="#FFFFFF", dash=None, sw=2, rx=6):
    d = f' stroke-dasharray="{dash}"' if dash else ""
    out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}/>')


def text(x, y, s, size=15, color=INK, weight=400, anchor="start"):
    s = s.replace("&", "&amp;").replace("<", "&lt;")
    out.append(f'<text x="{x}" y="{y}" font-family="Inter" font-size="{size}" font-weight="{weight}" fill="{color}" text-anchor="{anchor}">{s}</text>')


def group(x, y, w, h, label, color, fill="none", dash=None):
    rect(x, y, w, h, color, fill, dash, 2, 4)
    text(x + 12, y + 24, label, 15, color, 600)


def node(x, y, w, h, title, lines, color):
    rect(x, y, w, h, color, "#FFFFFF", None, 2, 6)
    out.append(f'<rect x="{x}" y="{y}" width="8" height="{h}" fill="{color}"/>')
    text(x + 20, y + 26, title, 16, color, 600)
    for i, ln in enumerate(lines):
        text(x + 20, y + 50 + i * 20, ln, 13.5, MUTED)


def arrow(points, color=INK, dash=None, label=None, lx=None, ly=None):
    d = " ".join(("M" if i == 0 else "L") + f"{px} {py}" for i, (px, py) in enumerate(points))
    da = f' stroke-dasharray="{dash}"' if dash else ""
    out.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2"{da} marker-end="url(#a)"/>')
    if label:
        text(lx, ly, label, 13, color, 500)


# Title
text(40, 44, "FinOpsMind on AWS (eu-west-2): Bedrock access, secrets and model switching", 24, INK, 700)
text(40, 72, "No API keys: the ECS task role is the only identity. AWS APIs are reached privately through VPC endpoints.", 15, MUTED)

# Users
node(40, 420, 140, 70, "Users", ["HTTPS"], GREY)

# Workload account and VPC
group(215, 100, 1035, 810, "Workload account", INK)
group(240, 140, 720, 700, "VPC 10.20.0.0/16", GREEN)
group(260, 180, 290, 640, "Availability zone a", BLUE, dash="8 6")
group(570, 180, 270, 640, "Availability zone b", BLUE, dash="8 6")

# Public subnets
rect(272, 215, 266, 120, GREEN, "#EEF6EC", sw=1)
rect(582, 215, 246, 120, GREEN, "#EEF6EC", sw=1)
text(282, 235, "Public subnet", 13, GREEN, 600)
text(592, 235, "Public subnet", 13, GREEN, 600)
node(290, 245, 530, 46, "Application Load Balancer (HTTPS, TLS 1.3)", [], PURPLE)
node(375, 298, 150, 32, "NAT gateway", [], PURPLE)
node(668, 298, 150, 32, "NAT gateway", [], PURPLE)

# Private app subnets
rect(272, 350, 266, 250, BLUE, "#EAF3FA", sw=1)
rect(582, 350, 246, 250, BLUE, "#EAF3FA", sw=1)
text(528, 370, "Private subnet (app)", 13, BLUE, 600, "end")
text(818, 370, "Private subnet (app)", 13, BLUE, 600, "end")
node(285, 382, 240, 96, "Fargate: API + agents", ["Supervisor, 5 worker agents", "Task role, no keys"], ORANGE)
node(285, 490, 240, 98, "Fargate: MCP modules", ["Cost, AppMod, Remediation,", "Salesforce, Oracle, SAP"], ORANGE)
node(592, 382, 226, 96, "Fargate: API + agents", ["Same image, second AZ", "Task role, no keys"], ORANGE)
node(592, 490, 226, 98, "Fargate: MCP modules", ["2 tasks per service", "one per AZ"], ORANGE)

# Data subnets
rect(272, 615, 266, 190, BLUE, "#EAF3FA", sw=1)
rect(582, 615, 246, 190, BLUE, "#EAF3FA", sw=1)
text(528, 635, "Private subnet (data)", 13, BLUE, 600, "end")
text(818, 635, "Private subnet (data)", 13, BLUE, 600, "end")
node(285, 648, 240, 120, "RDS PostgreSQL", ["Primary, encrypted", "Password managed and", "rotated by RDS"], PURPLE)
node(592, 648, 226, 120, "RDS PostgreSQL", ["Standby (Multi-AZ)", "Synchronous replica"], PURPLE)
arrow([(525, 708), (590, 708)], PURPLE, "5 4")

# Endpoints column (inside VPC)
node(852, 382, 96, 206, "VPC", ["endpoints", "", "bedrock", "secrets", "ssm", "ecr", "logs, sts"], TEAL)

# AWS managed services in the workload account
node(1000, 130, 230, 138, "Amazon Bedrock", ["EU inference profiles", "Approved models only", "Guardrail on every call", "Invocation logging"], TEAL)
node(1000, 300, 230, 92, "SSM Parameter Store", ["Active model id", "Promote after evals"], TEAL)
node(1000, 420, 230, 72, "Amazon ECR", ["One image, scanned"], ORANGE)
node(1000, 520, 230, 92, "RDS managed secret", ["DB credentials", "Rotated by RDS"], RED)
node(1000, 640, 230, 92, "CloudWatch, CloudTrail", ["App and model logs", "Who called what, when"], GREY)

# Security account
group(1290, 380, 320, 360, "Security account", RED)
node(1310, 420, 280, 140, "AWS Secrets Manager", ["Salesforce, Oracle, SAP tokens", "Alert webhook URL", "Readable only by task role", "only via our VPC endpoint"], RED)
node(1310, 580, 280, 130, "AWS KMS key", ["Customer managed", "Owned by security team", "Decrypt only via", "Secrets Manager"], RED)
arrow([(1450, 580), (1450, 562)], RED, "5 4")

# External SaaS and ERP
node(1290, 130, 320, 92, "Salesforce, Oracle Fusion, S/4HANA", ["Read only APIs over HTTPS", "via NAT gateways"], GREY)

# Flows
arrow([(180, 455), (230, 455), (230, 268), (288, 268)])
arrow([(330, 291), (330, 380)])
arrow([(630, 291), (630, 380)])
arrow([(818, 430), (850, 430)], TEAL)
arrow([(525, 560), (555, 560), (555, 607), (840, 607), (840, 540), (850, 540)], TEAL)
# endpoint bus to services
arrow([(948, 485), (975, 485), (975, 200), (998, 200)], TEAL)
arrow([(975, 346), (998, 346)], TEAL)
arrow([(975, 456), (998, 456)], TEAL)
arrow([(975, 485), (975, 566), (998, 566)], TEAL)
arrow([(975, 566), (975, 686), (998, 686)], TEAL)
arrow([(975, 686), (975, 875), (1270, 875), (1270, 490), (1308, 490)], RED,
      label="Cross account, via private endpoint", lx=990, ly=897)
arrow([(818, 314), (870, 314), (870, 290), (1265, 290), (1265, 176), (1288, 176)], GREY)
arrow([(330, 588), (330, 646)], PURPLE)
arrow([(630, 588), (630, 646)], PURPLE)

# Legend
text(40, 930, "All data in the repository is synthetic. Terraform: infra/aws. Design notes: docs/aws-bedrock-and-secrets.md", 13, MUTED)

svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">'
       '<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">'
       '<path d="M0 0 L10 5 L0 10 z" fill="context-stroke"/></marker></defs>'
       f'<rect width="{W}" height="{H}" fill="#FFFFFF"/>' + "".join(out) + "</svg>")
open(sys.argv[1] + ".svg", "w").write(svg)
cairosvg.svg2png(bytestring=svg.encode(), write_to=sys.argv[1] + ".png", output_width=W * 2)
