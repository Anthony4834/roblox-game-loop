"""One-step client for a trusted Codex computer-use interposer. No worker or login route.

The host is an installation dependency, never a path supplied by the game. One
request can observe the signed-in Creator Hub or compare and commit ONE named
control. No browser scripts, raw page text, cookies or credentials cross here.
"""
from __future__ import annotations

import secrets
import subprocess

from contracts import Fault, _HOME, _require, _sha, canonical, safe
from release.broker import _clean_env, _json, _user_owned
from studio import guard

_HOST = "release/codex-hub.exe"
_CHANNEL = "codex_computer_use_signed_in_creator_hub"


class CodexHub:
    mediated = True

    def __init__(self, ctx, frozen):
        self.ctx = ctx
        self.frozen = frozen
        self.target = ctx.read("Target", frozen["target"])
        self.dossier = ctx.read("Dossier", frozen["dossier"])

    def _host(self):
        from release.broker import _active
        from draft import harness
        pin = _json(self.ctx.raw(harness(_active.get().events, self.ctx.read))).get(_HOST)
        _require(pin, "hub_step_unmediated")
        path = safe(_HOME, _HOST)
        _require(_user_owned(path) and _sha(path.read_bytes()) == pin, "hub_installation_drift")
        return path

    def _call(self, method, **params):
        path = self._host()
        target = {k: self.target[k] for k in ("owner", "universe", "root", "version")}
        request = dict(v=1, channel=_CHANNEL, nonce=secrets.token_hex(16), method=method,
                       target=target, draft=self.frozen["digest"], params=params)
        raw = canonical(request) + b"\n"

        def step():
            try:
                reply = subprocess.run([str(path), "--one-step"], cwd=path.parent, input=raw,
                                       capture_output=True, timeout=30, env=_clean_env(), close_fds=True,
                                       creationflags=subprocess.CREATE_NO_WINDOW)
            except (OSError, subprocess.SubprocessError):
                raise Fault("hub_transport", "No confirmed Hub reply") from None
            _require(reply.returncode == 0 and not reply.stderr and len(reply.stdout) <= 262144, "hub_transport")
            data = _json(reply.stdout)
            _require(data == dict(request=_sha(raw), channel=_CHANNEL, target=target, result=data["result"]),
                     "hub_reply")
            return data["result"]

        return guard.guarded(self.ctx, step)

    def eligibility(self, target):
        _require(target == self.target, "hub_identity")
        return self._call("eligibility")

    def planned_views(self, target, dossier):
        _require(target == self.target and dossier == self.dossier, "owner_approval_scope")
        # Freeze the actual form before allowing a proposal. The interposer cannot invent
        # eligibility or change the questionnaire based on the proposed responses.
        answers = {x["question"]: x["response"] for x in dossier["answers"]}
        result = self._call("plan", answers=answers, audience=dossier["audience"])
        _require(result["questions"] == list(answers) and result["attestationRequired"] is False,
                 "hub_form_changed")
        return result["views"]

    def observe(self, universe, step):
        _require(universe == self.target["universe"], "hub_identity")
        return self._call("observe", step=step)

    def compare_and_act(self, request):
        _require(_sha(canonical(request["expected"])) == request["screen"], "screen_changed")
        return self._call("compare_and_act", **request)

    def reach(self, universe):
        _require(universe == self.target["universe"], "hub_identity")
        return self._call("reach")

    def effective(self, universe, kind, hosted):
        items = self.ctx.read("Catalog", self.dossier["commerce"])["items"]
        _require(universe == self.target["universe"] and any(
                 x["kind"] == kind and x["hosted"] == hosted for x in items), "sale_scope")
        reply = self._call("effective", kind=kind, hosted=hosted)
        _require(type(reply["price"]) is int and type(reply["forSale"]) is bool, "sale_unknown")
        return reply["price"], reply["forSale"]
