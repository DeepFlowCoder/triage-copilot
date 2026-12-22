"""A model stand-in for live-mode tests: it answers each agent step from a fixed script.

It replaces litellm's network call only, so the ADK agent, its tools and the cache run as in
the deployed app.
"""

import json

import litellm


def tool_call(name, args, n=0):
    """An assistant turn that calls one tool; `n` keeps the ids of repeated calls distinct."""
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": f"call-{name}-{n}",
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(args)},
            }
        ],
    }


def script(monkeypatch, steps, tokens=(100, 20)):
    """Answer the n-th model call with `steps[n]` (the last step repeats); returns the requests."""
    prompt_tokens, completion_tokens = tokens
    calls = []
    # The Gemini request clock would make every scripted call wait 4.5 s.
    monkeypatch.setattr("triage_copilot.agent.llm.PACE_S", {})

    async def acompletion(**kwargs):
        message = steps[min(len(calls), len(steps) - 1)]
        calls.append(kwargs["messages"])
        return litellm.ModelResponse(
            choices=[{"index": 0, "finish_reason": "stop", "message": message}],
            usage=litellm.Usage(
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=prompt_tokens + completion_tokens,
            ),
        )

    monkeypatch.setattr("triage_copilot.agent.llm.litellm.acompletion", acompletion)
    return calls


def verifier(*answers):
    """A verifier provider: its n-th call returns `answers[n]`, one bool per claim (last repeats).

    An answer of None is a reply with no verdict. Each prompt it receives is kept in `.prompts`,
    the model it was asked as in `.models`.
    """
    from triage_copilot.evals.providers import Completion

    prompts, models = [], []

    def provider(model, prompt, cap, response_format=None):
        answer = answers[min(len(prompts), len(answers) - 1)]
        prompts.append(prompt)
        models.append(model.name)
        if answer is None:
            return Completion("I cannot tell.", 150, 30, 0.2, "stop")
        verdicts = [
            {"claim": n, "supported": ok, "note": "" if ok else "no source states the deadline"}
            for n, ok in enumerate(answer, 1)
        ]
        return Completion(json.dumps({"verdicts": verdicts}), 150, 30, 0.2, "stop")

    provider.prompts, provider.models = prompts, models
    return provider
