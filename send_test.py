import json
import httpx

url = "http://127.0.0.1:8000/run"
session_url = "http://127.0.0.1:8000/apps/expense_agent/users/test_user_alice/sessions/session_alice_1"

def main():
    # Create session first
    print("Creating session...")
    try:
        r_sess = httpx.post(session_url, json={})
        print(f"Session creation status: {r_sess.status_code}")
    except Exception as e:
        print(f"Failed to create session: {e}")

    expense_payload = {
        "amount": 150.0,
        "submitter": "alice@company.com",
        "category": "software",
        "description": "IDE License",
        "date": "2026-06-06"
    }

    payload = {
        "appName": "expense_agent",
        "userId": "test_user_alice",
        "sessionId": "session_alice_1",
        "newMessage": {
            "role": "user",
            "parts": [
                {
                    "text": json.dumps(expense_payload)
                }
            ]
        }
    }

    print("Sending payload...")
    try:
        response = httpx.post(url, json=payload, timeout=30.0)
        print(f"Status Code: {response.status_code}")
        print("Response JSON:")
        print(json.dumps(response.json(), indent=2))
    except Exception as e:
        print(f"Error occurred: {e}")

if __name__ == "__main__":
    main()
