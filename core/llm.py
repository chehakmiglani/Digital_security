import os
import json
import logging
from typing import Dict, Any
from core.llm_prompts import get_system_prompt, get_few_shot_examples

logger = logging.getLogger(__name__)


def llm_triage(incident: Dict[str, Any], lookups: Dict[str, Any]) -> Dict[str, Any]:
    """Call OpenAI (function-calling) to produce a structured triage result with improved prompts.

    Returns a dict compatible with our Triage model fields. Falls back to a
    stubbed triage result when OPENAI_API_KEY is not set or on errors.
    """
    openai_api_key = os.getenv("OPENAI_API_KEY")
    model = os.getenv("LLM_MODEL", "gpt-4o-mini")

    # default stub result
    stub = {
        "mitre_tags": ["TTP_UNKNOWN"],
        "llm_summary": "LLM disabled or failed; returning stubbed triage.",
        "recommendations": {"primary": {}, "secondary": {}},
        "confidence": "0.0",
        "model": "none",
        "tokens": {"prompt_tokens": 0, "completion_tokens": 0},
    }

    if not openai_api_key:
        logger.info("OPENAI_API_KEY not set; skipping LLM triage and returning stub.")
        return stub

    try:
        import openai

        openai.api_key = openai_api_key

        # define the function schema we expect the model to call
        functions = [
            {
                "name": "report_triage",
                "description": "Return a structured triage report for a security incident with MITRE ATT&CK mapping and remediation recommendations.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "mitre_tags": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "MITRE ATT&CK tactic/technique codes (e.g., T1001, T1078)"
                        },
                        "llm_summary": {
                            "type": "string",
                            "description": "Plain-English 1-2 sentence summary of the incident"
                        },
                        "severity": {
                            "type": "string",
                            "enum": ["LOW", "MEDIUM", "HIGH", "CRITICAL"],
                            "description": "Estimated severity based on signal and business impact"
                        },
                        "confidence": {
                            "type": "number",
                            "minimum": 0.0,
                            "maximum": 1.0,
                            "description": "Confidence in findings (0.0-1.0). 0.9+ = definitive, 0.5-0.7 = suspicious, <0.5 = low confidence"
                        },
                        "recommendations": {
                            "type": "object",
                            "properties": {
                                "primary": {
                                    "type": "object",
                                    "properties": {
                                        "action": {"type": "string", "description": "Primary remediation action"},
                                        "rationale": {"type": "string", "description": "Why this action is recommended"},
                                        "params": {"type": "object", "description": "Parameters for the action"}
                                    }
                                },
                                "secondary": {
                                    "type": "object",
                                    "properties": {
                                        "action": {"type": "string", "description": "Secondary/follow-up action"},
                                        "rationale": {"type": "string", "description": "Why this action is recommended"},
                                        "params": {"type": "object", "description": "Parameters for the action"}
                                    }
                                }
                            },
                            "description": "Recommended remediation actions with rationale"
                        }
                    },
                    "required": ["llm_summary", "mitre_tags", "confidence", "recommendations"],
                },
            }
        ]

        # Build system prompt with examples
        system_prompt = get_system_prompt()
        examples = get_few_shot_examples()
        
        # Include few-shot examples in system prompt
        example_text = "\n## Few-Shot Examples:\n"
        for i, ex in enumerate(examples, 1):
            example_text += f"\n### Example {i}:\n"
            example_text += f"**Alert**: {json.dumps(ex['alert'], indent=2)}\n"
            example_text += f"**Triage**: {json.dumps(ex['triage'], indent=2)}\n"
        
        enhanced_system_prompt = system_prompt + example_text

        # build prompt messages
        messages = [
            {"role": "system", "content": enhanced_system_prompt},
            {"role": "user", "content": f"Incident to analyze:\n{json.dumps(incident, indent=2)}\n\nContext (lookups):\n{json.dumps(lookups, indent=2)}"},
        ]

        resp = openai.ChatCompletion.create(
            model=model,
            messages=messages,
            functions=functions,
            function_call="auto",
            temperature=0.0,
            max_tokens=1200,
        )

        # extract function call arguments if present
        choice = resp.choices[0]
        message = choice.get('message', {})
        
        # Handle both dict and object responses from openai library
        if isinstance(message, dict):
            func_call = message.get('function_call', {})
        else:
            func_call = getattr(message, 'function_call', None) or {}
        
        args = {}
        if func_call:
            args_text = func_call.get('arguments') if isinstance(func_call, dict) else getattr(func_call, 'arguments', '')
            if args_text:
                try:
                    args = json.loads(args_text)
                except Exception as e:
                    logger.warning(f"Failed to parse function arguments: {e}")
                    args = {}
        
        if not args:
            # fallback: parse assistant content
            content = message.get('content', '') if isinstance(message, dict) else getattr(message, 'content', '')
            args = {
                "llm_summary": content,
                "recommendations": {"primary": {}, "secondary": {}},
                "confidence": 0.5,
                "mitre_tags": [],
                "severity": "MEDIUM"
            }

        triage = {
            "mitre_tags": args.get("mitre_tags", []),
            "llm_summary": args.get("llm_summary", ""),
            "recommendations": args.get("recommendations", {"primary": {}, "secondary": {}}),
            "confidence": str(args.get("confidence", 0.0)),
            "severity": args.get("severity", "MEDIUM"),
            "model": model,
            "tokens": {"prompt_tokens": resp.get("usage", {}).get("prompt_tokens", 0), "completion_tokens": resp.get("usage", {}).get("completion_tokens", 0)},
        }

        logger.info(f"LLM triage completed: {triage['llm_summary'][:100]}... (confidence: {triage['confidence']})")
        return triage
    except Exception as e:
        logger.exception("LLM triage failed: %s", e)
        return stub
