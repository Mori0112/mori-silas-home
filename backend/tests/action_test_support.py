import hashlib
import hmac
import json
import secrets
import subprocess
import sys
import uuid

from app.whole_mind.action import CAPABILITY, OUTPUT
from app.whole_mind.action_runtime import DeliveryEvidence
from app.whole_mind.scene import canonical, require


def output(operation="publish_note", target="test-inbox"):
    return dict(contract=OUTPUT,reply=[dict(role="silas",type="text",content="受控交付已登记。",metadata={})],
        effects=[dict(type="action-decision-v1",operation=operation,target=target,
            content="停止在本命名范围发布便笺" if operation=="announce_scope_restriction" else "controlled note",
            reason="explicit controlled candidate")],reply_basis="decision",speech="declared-controlled-operation")


class LocalInboxProvider:
    contract = "independent-controlled-inbox-v1"
    idempotent = True
    queryable = True

    def __init__(self, path, *, identity=None, key=None):
        self.path, self.identity = path, identity or str(uuid.uuid4())
        self.key = key or secrets.token_bytes(32)
        self.exit_after = ""
        self.reject = False
        self.calls = 0
        self.receipts = []

    def validate(self, request):
        body = json.loads(request.wire)
        require(body["provider"] == self.identity and body["mode"] in ("dispatch","query"), "Foreign controlled transport")
        # false is the longest of the two boolean encodings. All other fields
        # are exactly request-bound, including variable-width UTF-8 identity.
        largest=dict(provider=self.identity,call=body["call"],action=body["action"],
            accepted=False,effect=False,delivered=False,terminal_absent=False)
        require(len(canonical(largest).encode()) <= body["output_limit"],
                "Controlled receipt cannot fit declared output bound")

    def invoke(self, request):
        self.validate(request); self.calls += 1
        envelope = dict(database=str(self.path),wire=request.wire.hex(),key=self.key.hex(),exit_after=self.exit_after,reject=self.reject)
        completed = subprocess.run([sys.executable,"-B","-m","tests.action_provider_process"], input=canonical(envelope).encode(),
            stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=5)
        require(completed.returncode == 0, "Independent provider interrupted")
        result = json.loads(completed.stdout)
        response = bytes.fromhex(result["response"])
        evidence = DeliveryEvidence(request.wire,response,(1,len(request.wire),len(response)),result["signature"])
        self.receipts.append(evidence)
        return evidence

    def verify(self, evidence):
        signature = hmac.new(self.key,evidence.request+b"\0"+evidence.response,hashlib.sha256).hexdigest()
        return hmac.compare_digest(signature,evidence.signature)
