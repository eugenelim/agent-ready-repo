"""AWS metadata capture policy; IAM remains the authorization boundary."""

import re

import envlib as e

ALLOW = {}
for service, verbs in {
    "sts": "get-caller-identity",
    "ec2": (
        "describe-instances describe-security-groups describe-vpcs describe-subnets "
        "describe-vpc-endpoints describe-images describe-snapshots describe-volumes "
        "describe-tags describe-addresses describe-key-pairs describe-network-interfaces "
        "describe-internet-gateways describe-nat-gateways"
    ),
    "iam": (
        "list-policies list-roles get-role list-attached-role-policies list-role-policies "
        "get-role-policy list-instance-profiles get-instance-profile"
    ),
    "rds": (
        "describe-db-snapshots describe-db-instance-automated-backups describe-db-instances "
        "describe-db-subnet-groups describe-db-parameter-groups"
    ),
    "logs": "describe-log-groups describe-log-streams",
    "cloudtrail": "lookup-events list-event-data-stores get-event-data-store",
    "scheduler": "list-schedule-groups get-schedule-group",
    "dynamodb": "describe-table get-item list-tables",
    "s3api": "list-buckets get-bucket-location get-bucket-tagging head-bucket",
    "ssm": "describe-parameters",
    "redshift": "describe-clusters",
    "kms": "describe-key list-keys",
    "cloudformation": "list-stacks",
}.items():
    for verb in verbs.split():
        ALLOW[service, verb] = {
            "reason": "Read selected " + service + " metadata.",
            "required_args": ("--consistent-read",)
            if (service, verb) == ("dynamodb", "get-item")
            else (),
        }

DENY_NOTES = {}
for service, verbs in {
    "sts": "get-session-token get-federation-token assume-role",
    "ecr": "get-login-password",
    "secretsmanager": "get-secret-value",
    "ssm": "get-parameter get-parameters get-parameters-by-path",
    "s3api": "get-object",
    "logs": "get-log-events filter-log-events",
    "lambda": "get-function",
    "kms": "decrypt",
    "cognito-identity": "get-id get-credentials-for-identity",
    "codeartifact": "get-authorization-token",
    "rds": "generate-db-auth-token",
    "ec2": "get-password-data",
}.items():
    for verb in verbs.split():
        DENY_NOTES[service, verb] = (
            "Returns content, decrypts data, or obtains credentials/identity."
        )

GLOBAL_DENY = frozenset([
    "--profile",
    "--region",
    "--endpoint-url",
    "--no-verify-ssl",
    "--debug",
    "--cli-input-json",
    "--cli-input-yaml",
    "--ca-bundle",
    "--output",
    "--no-sign-request",
    "--color",
    "--generate-cli-skeleton",
])
IDENTITY_ARGV = ["sts", "get-caller-identity"]
INSTALL_HINT = "Install the AWS CLI and make aws available on PATH."


def check_step(step):
    if not isinstance(step, dict):
        return False, "bad-step"
    label, service, verb, args = (step.get(k) for k in ("label", "service", "verb", "args"))
    if (
        not isinstance(label, str)
        or not label.strip()
        or len(label) > 80
        or any(
            not isinstance(x, str) or not re.fullmatch(r"[a-z0-9-]{2,40}", x)
            for x in (service, verb)
        )
        or not isinstance(args, list)
        or len(args) > 50
        or any(not isinstance(x, str) or len(x) > 1024 or "\0" in x for x in args)
    ):
        return False, "bad-step"
    flags = [x.split("=", 1)[0] for x in args if x.startswith("--")]
    if any(re.search(r"\{[A-Z][A-Z0-9_]*\}", x) for x in args):
        return False, "placeholder"
    if len(flags) != len(set(flags)):
        return False, "repeated-flag"
    purpose = step.get("purpose")
    if purpose is not None and (
        not isinstance(purpose, str) or len(purpose) > 200 or e.scan_text(purpose)
    ):
        return (
            False,
            "bad-purpose",
        )  # a purpose is copied into the chain, so it is scanned like any shared text
    if (service, verb) in DENY_NOTES:
        return False, "denied-verb"
    if (service, verb) not in ALLOW:
        return False, "not-allowed"
    # The CLI accepts unique prefixes of long options, so refuse any prefix of a denied name too.
    if any(
        x.split("=", 1)[0] in GLOBAL_DENY
        or (x.startswith("--") and any(g.startswith(x.split("=", 1)[0]) for g in GLOBAL_DENY))
        for x in args
    ):
        return False, "global-option"
    if any(
        x.startswith(("file://", "fileb://"))
        or ("=" in x and x.split("=", 1)[1].startswith(("file://", "fileb://")))
        for x in args
    ):
        return False, "file-value"
    if any(x not in args for x in ALLOW[service, verb]["required_args"]) or any(
        x.startswith("--no-c") and "--no-consistent-read".startswith(x.split("=", 1)[0])
        for x in args
    ):
        return False, "required-arg"
    return True, "ok"


def build_argv(profile_name, region, step):
    return [
        "aws",
        "--profile",
        profile_name,
        "--region",
        region,
        step["service"],
        step["verb"],
        *step["args"],
        "--output",
        "json",
    ]


def parse_identity(stdout):
    obj = e.load_json_line(stdout)
    arn = obj.get("Arn")
    if not isinstance(arn, str):
        raise ValueError("invalid input")
    match = re.fullmatch(r"arn:[a-z0-9-]+:(sts|iam)::([0-9]{12}):(.+)", arn)
    if not match:
        raise ValueError("invalid input")
    service, account, resource = match.groups()
    parts = resource.split("/")
    if service == "sts" and len(parts) == 3 and parts[0] == "assumed-role" and all(parts):
        return account + "/" + parts[1]
    if service == "iam" and len(parts) >= 2 and parts[0] == "role" and all(parts):
        return account + "/" + parts[-1]
    return account + "/<non-role>"


def child_env(parent):
    result = {k: v for k, v in parent.items() if k in ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR")}
    result.update(AWS_PAGER="", AWS_EC2_METADATA_DISABLED="true")
    return result
