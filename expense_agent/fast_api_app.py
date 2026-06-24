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
import base64
import json
import logging
import os
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
import vertexai
from dotenv import load_dotenv
from google.genai import types

# Import ADK internals to build the server with DevUI and SQLite persistence
from google.adk.cli.dev_server import DevServer
from google.adk.cli.utils.agent_loader import AgentLoader
from google.adk.cli.utils.service_factory import (
    create_session_service_from_options,
    create_artifact_service_from_options,
    create_memory_service_from_options,
)
from google.adk.auth.credential_service.in_memory_credential_service import InMemoryCredentialService
from google.adk.evaluation.local_eval_sets_manager import LocalEvalSetsManager
from google.adk.evaluation.local_eval_set_results_manager import LocalEvalSetResultsManager

from expense_agent.agent import root_agent

load_dotenv()

# Standard configurations
os.environ["OTEL_TO_CLOUD"] = "False"
os.environ["GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY"] = "false"

vertexai.init()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("ambient_expense_agent_server")

# Standard ADK setup mimicking get_fast_api_app in google/adk/cli/fast_api.py
agents_dir = "expense_agent"
agents_path = Path(agents_dir).resolve()
single_agent_name = agents_path.name
parent_agents_dir = str(agents_path.parent)

eval_sets_manager = LocalEvalSetsManager(agents_dir=parent_agents_dir)
eval_set_results_manager = LocalEvalSetResultsManager(agents_dir=parent_agents_dir)

agent_loader = AgentLoader(agents_dir)
agent_loader._set_single_agent_mode(single_agent_name, parent_agents_dir)

# Initialize memory, session, and artifact services using local SQLite persistence
memory_service = create_memory_service_from_options(
    base_dir=parent_agents_dir,
)
session_service = create_session_service_from_options(
    base_dir=parent_agents_dir,
    use_local_storage=True,
)
artifact_service = create_artifact_service_from_options(
    base_dir=parent_agents_dir,
    use_local_storage=True,
)
credential_service = InMemoryCredentialService()

# Build the DevServer instance containing the standard endpoints (e.g. debug, graph, test)
adk_web_server = DevServer(
    agent_loader=agent_loader,
    session_service=session_service,
    artifact_service=artifact_service,
    memory_service=memory_service,
    credential_service=credential_service,
    eval_sets_manager=eval_sets_manager,
    eval_set_results_manager=eval_set_results_manager,
    agents_dir=parent_agents_dir,
)
adk_web_server.default_app_name = single_agent_name

# Configure static assets path for the Angular-based DevUI
import google.adk.cli.fast_api
adk_cli_dir = Path(google.adk.cli.fast_api.__file__).parent.resolve()
ANGULAR_DIST_PATH = adk_cli_dir / "browser"

extra_fast_api_args = {
    "web_assets_dir": ANGULAR_DIST_PATH,
}

# Create the standard ADK FastAPI app (which mounts the DevUI and all standard endpoints)
app = adk_web_server.get_fast_api_app(
    otel_to_cloud=False,
    **extra_fast_api_args,
)

# Manually register builder endpoints for agent UI editing
from google.adk.cli.fast_api import _register_builder_endpoints
_register_builder_endpoints(app, web=True, agents_dir=parent_agents_dir)


@app.post("/")
@app.post("/pubsub")
@app.post("/trigger")
async def trigger_pubsub(request: Request):
    """Event driven entry point accepting Pub/Sub push triggers."""
    try:
        payload = await request.json()
    except Exception as e:
        logger.error(f"Failed to parse JSON body: {e}")
        raise HTTPException(status_code=400, detail="Invalid JSON body")

    logger.info(f"Received Pub/Sub message: {payload}")

    # Decode incoming base64 Pub/Sub payload if present
    message_data = payload.get("message", {})
    raw_data = message_data.get("data")
    if isinstance(raw_data, str) and raw_data:
        try:
            decoded_bytes = base64.b64decode(raw_data, validate=True)
            decoded_str = decoded_bytes.decode("utf-8")
            decoded_dict = json.loads(decoded_str)
            payload["message"]["data"] = decoded_dict
            logger.info(f"Decoded base64 Pub/Sub payload: {decoded_dict}")
        except Exception as e:
            logger.warning(f"Data was not base64-encoded or failed to decode: {e}")

    # Normalize fully-qualified subscription path down to short name
    subscription_path = payload.get("subscription", "")
    sub_short_name = "default_subscription"
    if subscription_path:
        sub_short_name = subscription_path.split("/")[-1]
        logger.info(f"Normalized subscription path '{subscription_path}' to '{sub_short_name}'")

    message_id = message_data.get("messageId") or message_data.get("message_id")
    
    # Keep session records readable using normalized subscription as user_id
    user_id = sub_short_name
    session_id = f"sess_{message_id}" if message_id else f"sess_{uuid.uuid4().hex}"

    logger.info(f"Instantiating ADK session: user_id='{user_id}', session_id='{session_id}'")

    # Check if session exists, create if not
    session = await session_service.get_session(app_name="expense_agent", user_id=user_id, session_id=session_id)
    if not session:
        await session_service.create_session(app_name="expense_agent", user_id=user_id, session_id=session_id)

    newMessage = types.Content(
        role="user",
        parts=[types.Part.from_text(text=json.dumps(payload))]
    )

    try:
        # Retrieve the cached/initialized runner
        runner = await adk_web_server.get_runner_async("expense_agent")
        events = []
        async for event in runner.run_async(
            new_message=newMessage,
            user_id=user_id,
            session_id=session_id
        ):
            events.append(event)
            logger.info(f"Workflow Event: {event}")
    except Exception as e:
        logger.error(f"Workflow execution failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

    # Detect if workflow paused / interrupted for manager review
    interrupted = False
    for e in events:
        if e.long_running_tool_ids and "human_decision" in e.long_running_tool_ids:
            interrupted = True
        elif e.content and e.content.parts:
            for part in e.content.parts:
                fn_call = getattr(part, "function_call", None)
                if fn_call and fn_call.name == "adk_request_input":
                    interrupted = True

    return {
        "status": "success",
        "user_id": user_id,
        "session_id": session_id,
        "interrupted": interrupted,
        "events_count": len(events)
    }
