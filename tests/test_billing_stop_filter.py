"""infra/billing_stop_filter.js drops budget notices below the budget and keeps every other message.

Pub/Sub runs the filter on each message published to the billing-stop topic. A dropped notice
starts no billing-stop workflow run, so it costs no Workflows steps; a kept one reaches the
workflow, which unlinks billing when the cost has reached the budget.
"""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

INFRA = Path(__file__).parent.parent / "infra"
FILTER = INFRA / "billing_stop_filter.js"
NODE = shutil.which("node")

# Loads the filter into a fresh context holding only ECMAScript built-ins, as Pub/Sub's UDF
# runtime does, and applies the function Terraform names to each message on standard input.
HARNESS = """
const fs = require("fs");
const vm = require("vm");
const [file, name] = process.argv.slice(1);
const transform = vm.runInNewContext(fs.readFileSync(file, "utf8") + "\\n" + name);
const messages = JSON.parse(fs.readFileSync(0, "utf8"));
const metadata = { message_id: "1", publish_time: "2026-12-17T05:15:44Z" };
process.stdout.write(JSON.stringify(messages.map((m) => transform(m, metadata))));
"""

ATTRIBUTES = {
    "billingAccountId": "01D4EE-079462-DFD6EC",
    "budgetId": "de72f49d-779b-4945-a127-4d6ce8def0bb",
    "schemaVersion": "1.0",
}

pytestmark = pytest.mark.skipif(NODE is None, reason="needs node to run the Pub/Sub transform")


def notice(cost, budget=0.01, **extra):
    return json.dumps(
        {
            "budgetDisplayName": "Triage Copilot billing stop",
            **extra,
            "costAmount": cost,
            "costIntervalStart": "2026-12-01T08:00:00Z",
            "budgetAmount": budget,
            "budgetAmountType": "SPECIFIED_AMOUNT",
            "currencyCode": "MXN",
        }
    )


def function_name():
    match = re.search(r'function_name\s*=\s*"([^"]+)"', (INFRA / "main.tf").read_text())
    assert match, "main.tf names no function for the billing-stop topic's transform"
    return match.group(1)


def apply(*payloads):
    messages = [{"data": data, "attributes": ATTRIBUTES} for data in payloads]
    done = subprocess.run(
        [NODE, "-e", HARNESS, str(FILTER), function_name()],
        input=json.dumps(messages),
        capture_output=True,
        text=True,
        check=True,
    )
    return messages, json.loads(done.stdout)


def test_drops_notices_below_the_budget():
    _, results = apply(notice(0), notice(0.0099), notice(4.5, budget=10))
    assert results == [None, None, None]


def test_keeps_notices_at_or_over_the_budget_unchanged():
    messages, results = apply(
        notice(0.01, alertThresholdExceeded=1.0),
        notice(0.25, alertThresholdExceeded=1.0),
    )
    assert results == messages


@pytest.mark.parametrize(
    "data",
    [
        "not json",
        "",
        "null",
        "[]",
        json.dumps({"budgetDisplayName": "Triage Copilot billing stop", "budgetAmount": 0.01}),
        json.dumps({"costAmount": "0", "budgetAmount": 0.01}),
    ],
    ids=["not-json", "empty", "null", "list", "no-cost", "cost-as-text"],
)
def test_keeps_any_message_it_cannot_read(data):
    messages, results = apply(data)
    assert results == messages
