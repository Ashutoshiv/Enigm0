import uvicorn
import json
import asyncio
import threading
import time
import os
from fastapi import FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

# --- AUTO-CLEANUP PROTOCOL ---
# Automatically delete the annoying lock file on boot so you never have to do it manually again!
lock_file_path = "jarvis_bot.lock"
if os.path.exists(lock_file_path):
    try:
        os.remove(lock_file_path)
        print("[*] Old jarvis_bot.lock file swept and deleted.")
    except Exception as e:
        print(f"[!] Could not delete lock file: {e}")

# --- THE TFLITE NEURAL BYPASS ---
import sys
import types
try:
    import tensorflow.lite as tflite
    tflite_runtime = types.ModuleType('tflite_runtime')
    tflite_runtime.interpreter = tflite
    sys.modules['tflite_runtime'] = tflite_runtime
    sys.modules['tflite_runtime.interpreter'] = tflite
    print("[*] TFLite Engine successfully bypassed using TensorFlow.")
except ImportError:
    pass
# --------------------------------

import master  

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "X-ENIGM0-Approval"],
)


@app.get("/health")
async def health():
    return {"status": "ok", "service": "enigm0-api"}


@app.get("/api/approvals/pending")
async def pending_approvals():
    return {"items": await asyncio.to_thread(master.list_pending_approvals)}


def _check_approval_origin(approval_header: str | None):
    if approval_header != "explicit-user-approval":
        raise HTTPException(status_code=403, detail="Explicit desktop approval header is required.")


@app.post("/api/approvals/{ticket_id}/approve")
async def approve_pending_action(
    ticket_id: str,
    approval_header: str | None = Header(default=None, alias="X-ENIGM0-Approval"),
):
    _check_approval_origin(approval_header)
    result = await asyncio.to_thread(master.approve_action, ticket_id)
    if result.get("status") == "not_found":
        raise HTTPException(status_code=404, detail=result.get("message"))
    if result.get("status") == "expired":
        raise HTTPException(status_code=410, detail=result.get("message"))
    return result


@app.post("/api/approvals/{ticket_id}/reject")
async def reject_pending_action(
    ticket_id: str,
    approval_header: str | None = Header(default=None, alias="X-ENIGM0-Approval"),
):
    _check_approval_origin(approval_header)
    result = await asyncio.to_thread(master.reject_action, ticket_id)
    if result.get("status") == "not_found":
        raise HTTPException(status_code=404, detail=result.get("message"))
    return result


def autonomous_voice_core():
    print("[*] Autonomous Voice Core Online. Awaiting 'Hey Jarvis'...")
    time.sleep(2)
    try:
        master.speak("System online. I am running in the background, sir.")
    except Exception as e:
        print(f"[!] CRITICAL AUDIO ERROR: {e}")
    
    while True:
        try:
            if master.wait_for_wake_word():
                master.speak("I am here, sir.")
                
                is_active_session = True
                while is_active_session:
                    command = master.listen_for_command()
                    if not command:
                        master.speak("Standing by.")
                        is_active_session = False
                        continue
                        
                    # 1. THE STOP COMMAND: Instantly drops him back to background sleep
                    if any(word in command.lower() for word in ["stop", "shut down", "sleep", "exit", "goodbye", "jarvis stop", "cancel", "nevermind"]):
                        master.speak("Returning to standby, sir.")
                        is_active_session = False
                        continue
                    
                    # 2. NOISE FILTER: Ignore tiny background noises (coughs, chair squeaks)
                    if len(command.strip()) < 5:
                        continue
                    
                    print(f"[*] Voice Command Received: {command}")
                    ai_decision = master.ask_local_ai(command)
                    result_message = master.execute_command(ai_decision, origin='voice')
                    
                    if result_message.startswith("Approval required"):
                        master.speak("I need your approval in the ENIGM0 desktop interface.")
                    else:
                        master.speak(result_message)
                    
        except Exception as e:
            print(f"[!] Voice Engine Error: {e}")
            time.sleep(2)

@app.on_event("startup")
def startup_event():
    print("[*] Web Server Online. Starting configured background integrations...")
    try:
        master.start_background_services()
    except Exception as e:
        print(f"[!] Background service error: {e}")

    voice_enabled = os.getenv("ENIGM0_ENABLE_VOICE", "false").strip().lower() == "true"
    if voice_enabled:
        print("[*] Voice core explicitly enabled by ENIGM0_ENABLE_VOICE.")
        threading.Thread(target=autonomous_voice_core, daemon=True).start()
    else:
        print("[*] Voice core disabled. Set ENIGM0_ENABLE_VOICE=true to enable microphone and wake-word listening.")

@app.websocket("/ws/chat")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    print("\n[*] React UI connected to ENIGM0 via WebSockets!")
    
    try:
        while True:
            data = await websocket.receive_text()
            payload = json.loads(data)
            user_msg = payload.get("message", "")
            
            await websocket.send_json({"role": "system", "text": "Command received. Accessing neural pathways..."})
            
            master.active_chat_history.append(f"User: {user_msg}")
            
            def process_ai():
                ai_decision = master.ask_local_ai(user_msg)
                action = ai_decision.get("action", "chat")

                if action == "chat":
                    recent_memory = "\n".join(master.active_chat_history[-6:])
                    memory_injected_query = (
                        f"Recent Conversation Context:\n{recent_memory}"
                        f"\n\nUser's Current Command: {user_msg}"
                    )
                    ai_decision["target"] = memory_injected_query

                outcome = master.execute_command(
                    ai_decision, origin="web", include_metadata=True
                )
                return action, outcome

            action, outcome = await asyncio.to_thread(process_ai)

            response_role = (
                "approval_required"
                if outcome.get("status") == "approval_required"
                else "jarvis"
            )
            result_message = outcome.get("message", "The request could not be completed.")
            await websocket.send_json({
                "role": response_role,
                "action": action,
                "text": result_message,
                "approval": outcome.get("approval"),
                "status": outcome.get("status"),
            })
            if outcome.get("status") != "approval_required":
                asyncio.create_task(asyncio.to_thread(master.speak, result_message))
            
    except WebSocketDisconnect:
        print("\n[!] React UI Disconnected from WebSockets.")

if __name__ == "__main__":
    print("[*] J.A.R.V.I.S. Nexus API Online (Port 8000)")
    uvicorn.run(app, host="127.0.0.1", port=8000)