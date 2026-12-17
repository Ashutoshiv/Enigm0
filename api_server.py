import uvicorn
import asyncio
import threading
import os
from fastapi import FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager

from skills.security.instance_lock import (
    acquire_instance_lock,
    release_instance_lock,
)
from skills.security.websocket_protocol import parse_websocket_message

# --------------------------------

import master




@asynccontextmanager
async def lifespan(app: FastAPI):
    lock_acquired = False
    voice_stop_event = threading.Event()
    voice_thread = None
    voice_thread_started = False

    try:
        acquire_instance_lock()
        lock_acquired = True

        print("[*] Web Server Online. Starting configured background integrations...")

        try:
            master.start_background_services()
        except Exception as exc:
            print(f"[!] Background service error: {exc}")

        voice_enabled = (
            os.getenv("ENIGM0_ENABLE_VOICE", "false")
            .strip()
            .lower() == "true"
        )

        if voice_enabled:
            print("[*] Voice core explicitly enabled by ENIGM0_ENABLE_VOICE.")

            voice_thread = threading.Thread(
                target=autonomous_voice_core,
                args=(voice_stop_event,),
                name="ENIGM0-VoiceCore",
                daemon=True,
            )
            voice_thread.start()
            voice_thread_started = True
        else:
            print(
                "[*] Voice core disabled. Set ENIGM0_ENABLE_VOICE=true "
                "to enable microphone and wake-word listening."
            )

        yield

    finally:
        if lock_acquired:
            print("[*] ENIGM0 shutdown initiated.")

            voice_stop_event.set()

            if voice_thread_started:
                voice_thread.join(timeout=25)

            voice_stopped = (
                not voice_thread_started
                or voice_thread is None
                or not voice_thread.is_alive()
            )

            service_errors = {}

            try:
                service_errors = master.stop_background_services()
            except Exception as exc:
                service_errors["background_services"] = str(exc)
                print(f"[!] Background service shutdown error: {exc}")
            pending_speech = tuple(
                task
                for task in app.state.speech_tasks
                if not task.done()
            )

            if pending_speech:
                _, unfinished_speech = await asyncio.wait(
                    pending_speech,
                    timeout=25,
                )

                if unfinished_speech:
                    service_errors["speech"] = (
                        f"{len(unfinished_speech)} speech task(s) "
                        "did not stop within 25 seconds."
                    )
            if voice_stopped and not service_errors:
                release_instance_lock()
                print("[*] ENIGM0 instance lock released.")
            else:
                if not voice_stopped:
                    print(
                        "[!] Voice worker did not stop within 25 seconds."
                    )

                if service_errors:
                    print(
                        f"[!] Background services still have shutdown errors: "
                        f"{service_errors}"
                    )

                print(
                    "[!] Instance lock retained to prevent another instance."
                )

ALLOWED_WEBSOCKET_ORIGINS = (
    "http://127.0.0.1:5173",
    "http://localhost:5173",
)

app = FastAPI(lifespan=lifespan)
app.state.speech_tasks = set()

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(ALLOWED_WEBSOCKET_ORIGINS),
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



def autonomous_voice_core(stop_event):
    print("[*] Autonomous Voice Core Online. Awaiting 'Hey Jarvis'...")

    if stop_event.wait(2):
        return

    try:
        master.speak("System online. I am running in the background, sir.")
    except Exception as exc:
        print(f"[!] CRITICAL AUDIO ERROR: {exc}")

    while not stop_event.is_set():
        try:
            if not master.wait_for_wake_word(stop_event=stop_event):
                continue

            if stop_event.is_set():
                break

            master.speak("I am here, sir.")

            is_active_session = True

            while is_active_session and not stop_event.is_set():
                command = master.listen_for_command(stop_event=stop_event)

                if stop_event.is_set():
                    break

                if not command:
                    master.speak("Standing by.")
                    is_active_session = False
                    continue

                if any(
                    word in command.lower()
                    for word in [
                        "stop",
                        "shut down",
                        "sleep",
                        "exit",
                        "goodbye",
                        "jarvis stop",
                        "cancel",
                        "nevermind",
                    ]
                ):
                    master.speak("Returning to standby, sir.")
                    is_active_session = False
                    continue

                if len(command.strip()) < 5:
                    continue

                print(f"[*] Voice Command Received: {command}")
                ai_decision = master.ask_local_ai(command)
                result_message = master.execute_command(
                    ai_decision,
                    origin="voice",
                )

                if stop_event.is_set():
                    break

                if result_message.startswith("Approval required"):
                    master.speak(
                        "I need your approval in the ENIGM0 desktop interface."
                    )
                else:
                    master.speak(result_message)

        except Exception as exc:
            if stop_event.is_set():
                break

            print(f"[!] Voice Engine Error: {exc}")
            stop_event.wait(2)

    print("[*] Autonomous Voice Core stopped.")

def schedule_speech(text):
    """Schedule and track speech output owned by the API lifecycle."""
    task = asyncio.create_task(
        asyncio.to_thread(master.speak, text)
    )
    app.state.speech_tasks.add(task)

    def on_speech_done(completed_task):
        app.state.speech_tasks.discard(completed_task)

        try:
            completed_task.result()
        except asyncio.CancelledError:
            print("[!] Speech task was cancelled.")
        except Exception as exc:
            print(f"[!] Speech task failed: {exc}")

    task.add_done_callback(on_speech_done)
    return task

@app.websocket("/ws/chat")
async def websocket_endpoint(websocket: WebSocket):
    origin = websocket.headers.get("origin")

    if origin not in ALLOWED_WEBSOCKET_ORIGINS:
        await websocket.close(
            code=1008,
            reason="WebSocket origin is not allowed.",
        )
        return

    await websocket.accept()
    print("\n[*] React UI connected to ENIGM0 via WebSockets!")

    # Each connection owns its own conversation history and request lock.
    chat_history = []
    request_lock = asyncio.Lock()

    try:
        while True:
            data = await websocket.receive_text()

            user_msg, validation_error = parse_websocket_message(data)

            if validation_error:
                await websocket.send_json({
                    "role": "system",
                    "text": validation_error,
                    "status": "invalid_request",
                })
                continue

            def process_ai():
                ai_decision = master.ask_local_ai(
                    user_msg,
                    chat_history=chat_history,
                )

                action = ai_decision.get("action", "chat")


                outcome = master.execute_command(
                    ai_decision,
                    origin="web",
                    include_metadata=True,
                    chat_history=chat_history,
                )
                return action, outcome

            async with request_lock:
                history_start = len(chat_history)

                try:
                    chat_history.append(f"User: {user_msg}")
                    action, outcome = await asyncio.to_thread(process_ai)

                except Exception as exc:
                    del chat_history[history_start:]

                    print(f"[!] WebSocket request error: {exc}")
                    await websocket.send_json({
                        "role": "system",
                        "text": "The request could not be processed.",
                        "status": "error",
                    })
                    continue

                response_role = (
                    "approval_required"
                    if outcome.get("status") == "approval_required"
                    else "jarvis"
                )

                result_message = outcome.get(
                    "message",
                    "The request could not be completed.",
                )

                await websocket.send_json({
                    "role": response_role,
                    "action": action,
                    "text": result_message,
                    "approval": outcome.get("approval"),
                    "status": outcome.get("status"),
                })

                if outcome.get("status") != "approval_required":
                    schedule_speech(result_message)

    except WebSocketDisconnect:
        print("\n[!] React UI Disconnected from WebSockets.")

if __name__ == "__main__":
    print("[*] J.A.R.V.I.S. Nexus API Online (Port 8000)")
    uvicorn.run(
        app,
        host="127.0.0.1",
        port=8000,
        ws="websockets-sansio",
        ws_max_size=16 * 1024,
    )