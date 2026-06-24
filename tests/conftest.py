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

import os
from dotenv import load_dotenv
import google.auth

# Load user's actual .env configuration
load_dotenv()

# Verify if default GCP credentials exist. If they do not, mock them
# to prevent collection-time crashes in AdkApp imports.
try:
    google.auth.default()
except Exception:
    import unittest.mock
    google.auth.default = unittest.mock.MagicMock(
        return_value=(unittest.mock.MagicMock(), os.environ.get("GOOGLE_CLOUD_PROJECT", "mock-project-id"))
    )

# Apply defaults only if not already specified by the user
os.environ.setdefault("GOOGLE_CLOUD_PROJECT", "mock-project-id")
os.environ.setdefault("GOOGLE_CLOUD_LOCATION", "us-central1")
os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "False")
