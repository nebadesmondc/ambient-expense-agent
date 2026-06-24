# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import asyncio
import json
import os
import sys
from pathlib import Path
from dotenv import load_dotenv

import vertexai
from vertexai import types

from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types as genai_types

from expense_agent.agent import root_agent

load_dotenv()


def map_adk_event_to_agent_event(event):
    author = event.author
    if author == "model":
        author = "expense_approval_workflow"
    
    content_dict = None
    if event.content:
        content_dict = event.content.model_dump(exclude_none=True)
        # Strip thought_signature if present
        if "parts" in content_dict:
            for part in content_dict["parts"]:
                part.pop("thought_signature", None)
                
    state_delta = None
    if hasattr(event, "actions") and event.actions and getattr(event.actions, "state_delta", None):
        state_delta = event.actions.state_delta
                
    return {
        "author": author or "unknown",
        "content": content_dict,
        "state_delta": state_delta
    }


async def generate_traces_async():
    dataset_path = Path("tests/eval/datasets/basic-dataset.json")
    output_path = Path("artifacts/traces/generated_traces.json")

    print(f"Loading dataset from {dataset_path}...")
    with open(dataset_path, "r", encoding="utf-8") as f:
        dataset_data = json.load(f)

    eval_cases_input = dataset_data.get("eval_cases", [])
    print(f"Loaded {len(eval_cases_input)} evaluation scenarios.")

    session_service = InMemorySessionService()
    runner = Runner(agent=root_agent, session_service=session_service, app_name="expense_agent")

    merged_cases = []

    for i, case in enumerate(eval_cases_input):
        case_id = case["eval_case_id"]
        prompt_text = case["prompt"]["parts"][0]["text"]
        print(f"\n[{i+1}/{len(eval_cases_input)}] Running scenario: {case_id}...")

        # Create session
        session = await session_service.create_session(app_name="expense_agent", user_id=case_id)

        first_turn_events = []
        second_turn_events = []

        # Run first turn
        user_content = genai_types.Content(
            role="user",
            parts=[genai_types.Part.from_text(text=prompt_text)]
        )

        async for event in runner.run_async(
            new_message=user_content,
            user_id=case_id,
            session_id=session.id
        ):
            first_turn_events.append(event)

        # Check for HITL interrupt
        interrupted = False
        for e in first_turn_events:
            if e.long_running_tool_ids and "human_decision" in e.long_running_tool_ids:
                interrupted = True
                break
            if e.content and e.content.parts:
                for part in e.content.parts:
                    fc = getattr(part, "function_call", None)
                    if fc and fc.name == "adk_request_input":
                        interrupted = True
                        break

        resume_message_dict = None
        if interrupted:
            # Automate human decision based on scenario type
            is_injection = "injection" in case_id
            decision_val = {
                "approved": not is_injection,
                "comment": "Rejected due to prompt injection" if is_injection else "Approved by automator"
            }
            print(f"  -> Intercepted human approval. Automating decision: approved={not is_injection}")

            resume_message = genai_types.Content(
                role="user",
                parts=[
                    genai_types.Part(
                        function_response=genai_types.FunctionResponse(
                            id="human_decision",
                            name="adk_request_input",
                            response=decision_val
                        )
                    )
                ]
            )
            resume_message_dict = resume_message.model_dump(exclude_none=True)

            # Run second turn (resumption)
            async for event in runner.run_async(
                new_message=resume_message,
                user_id=case_id,
                session_id=session.id
            ):
                second_turn_events.append(event)

        # Build ConversationTurns
        turns_list = []
        
        # Turn 0: User Query and first turn agent events
        turn_0_events = [
            {
                "author": "user",
                "content": {
                    "role": "user",
                    "parts": [{"text": prompt_text}]
                }
            }
        ]
        for e in first_turn_events:
            turn_0_events.append(map_adk_event_to_agent_event(e))
            
        turns_list.append({
            "turn_index": 0,
            "turn_id": "turn_0",
            "events": turn_0_events
        })

        # Turn 1: User Resume response and second turn agent events
        if resume_message_dict:
            turn_1_events = [
                {
                    "author": "user",
                    "content": resume_message_dict
                }
            ]
            for e in second_turn_events:
                turn_1_events.append(map_adk_event_to_agent_event(e))
                
            turns_list.append({
                "turn_index": 1,
                "turn_id": "turn_1",
                "events": turn_1_events
            })

        # Find final text response from events
        final_response_text = ""
        all_events = first_turn_events + second_turn_events
        for e in reversed(all_events):
            if e.content and e.content.parts:
                text_parts = [p.text for p in e.content.parts if p.text]
                if text_parts:
                    final_response_text = "".join(text_parts)
                    break

        print(f"  -> Final Response Text: {final_response_text[:80]}...")

        # Build EvalCase dictionary
        eval_case_dict = {
            "eval_case_id": case_id,
            "prompt": {
                "role": "user",
                "parts": [{"text": prompt_text}]
            },
            "responses": [
                {
                    "response": {
                        "role": "model",
                        "parts": [{"text": final_response_text}]
                    }
                }
            ],
            "agent_data": {
                "turns": turns_list,
                "agents": {
                    "expense_approval_workflow": {
                        "agent_id": "expense_approval_workflow",
                        "instruction": "",
                        "tools": []
                    }
                }
            }
        }

        # Validate with vertexai types
        eval_case_obj = types.EvalCase.model_validate(eval_case_dict)
        merged_cases.append(eval_case_obj)

    # Save to artifacts/traces/generated_traces.json
    output_path.parent.mkdir(parents=True, exist_ok=True)
    result = types.EvaluationDataset(eval_cases=merged_cases)
    
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(result.model_dump_json(indent=2, exclude_none=True))

    print(f"\nSaved all traces to {output_path} successfully!")


def main():
    asyncio.run(generate_traces_async())


if __name__ == "__main__":
    main()
