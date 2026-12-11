# ADR 0005: Integration secrets in a separate security account

**Status:** accepted

## Context
Source modules need API tokens for Salesforce, Oracle Fusion and S/4HANA, and the supervisor needs an
alert webhook. A compromise of the workload, its image, its repository or its Terraform state must not
expose them, and the people who run the workload should not be able to change or export them.

Isolating a vault "in a different VPC" was considered. Secrets Manager is a regional service and does
not sit inside a VPC, so a VPC is a network path, not an isolation boundary. The AWS isolation boundary
is the account.

## Decision
* Integration secrets live in a dedicated security account, encrypted with a customer managed KMS key
  owned by that account.
* Each secret's resource policy allows `GetSecretValue` only to the workload task role, and only through
  the workload VPC's Secrets Manager endpoint; an explicit deny covers every other path.
* The KMS key allows the task role to decrypt only via Secrets Manager.
* Terraform creates secrets and policies but never values. Values are set by the security team, with
  optional rotation Lambdas.
* The app resolves secrets at runtime by ARN with a short cache (`secret_store.py`), so rotation needs
  no restart. The RDS master password remains RDS managed in the workload account.

## Consequences
* No secret exists in code, images, task definitions or Terraform state.
* Separation of duties: security owns values and keys, the workload team owns the app.
* Cross account setup adds a second Terraform provider and a role to assume in the security account.
* An organisation standardised on HashiCorp Vault can swap the backend in `secret_store.py`, using
  Vault's AWS IAM auth, without touching the rest of the app.
