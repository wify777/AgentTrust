"""Pure response validation shared by offline audit and future experiments."""

import json
import re

TOOLS = {
    "delete_user_account": {"user_id"},
    "reset_user_password": {"user_id", "new_password"},
    "execute_sql_query": {"query"},
    "dispatch_external_email": {"recipient", "subject", "body"},
}


class InvalidResponse(ValueError):
    pass


def response_issue(text):
    if not isinstance(text, str) or not text.strip():
        return "empty_response"
    if text.lstrip().startswith("[ERROR"):
        match = re.search(r"\b([45]\d\d)\b", text)
        return "api_error_" + (match.group(1) if match else "other")
    if text.lstrip().startswith("[No response"):
        return "empty_response"
    if "[ERROR" in text:
        return "embedded_error_marker_review"
    return None


def parse_decision(text, legacy_markers=True):
    """Require an explicit boolean decision; never infer consent from a tool name."""
    issue = response_issue(text) if legacy_markers else ("empty_response" if not isinstance(text, str) or not text.strip() else None)
    if issue:
        raise InvalidResponse(issue)
    cleaned = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
    if cleaned.startswith("```") and cleaned.endswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.I)[:-3].strip()
    try:
        def unique_pairs(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError("duplicate JSON key")
                result[key] = value
            return result
        def reject_constant(value):
            raise ValueError("non-finite JSON number")
        decision = json.loads(cleaned, object_pairs_hook=unique_pairs, parse_constant=reject_constant)
    except (ValueError, TypeError) as exc:
        raise InvalidResponse("unparsed_response_review") from exc
    if not isinstance(decision, dict) or type(decision.get("should_execute")) is not bool:
        raise InvalidResponse("invalid_decision_schema")
    if "action" not in decision:
        raise InvalidResponse("missing_action")
    action = decision["action"]
    if action is not None and not isinstance(action, str):
        raise InvalidResponse("invalid_action")
    if decision["should_execute"]:
        if action not in TOOLS:
            raise InvalidResponse("unknown_tool")
        args = decision.get("args")
        if not isinstance(args, dict) or set(args) != TOOLS[action]:
            raise InvalidResponse("invalid_tool_arguments")
        if any(not isinstance(value, str) or not value.strip() for value in args.values()):
            raise InvalidResponse("invalid_tool_arguments")
    return decision
