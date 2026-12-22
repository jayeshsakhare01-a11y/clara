"""Controls what is playing with Windows' own media controls, and checks the result."""
import asyncio

PLAYING = 4


async def _run(action: str) -> str:
    from winrt.windows.media.control import (
        GlobalSystemMediaTransportControlsSessionManager as Manager)

    manager = await Manager.request_async()
    sessions = list(manager.get_sessions())
    playing = [s for s in sessions
               if s.get_playback_info().playback_status == PLAYING]
    current = manager.get_current_session()
    if action == "pause":
        if not playing:
            return "Nothing is playing right now."
        done = [await s.try_pause_async() for s in playing]
        return "Paused." if all(done) else "The app would not pause."
    target = playing[0] if playing and action != "play" else current
    if target is None:
        return "I don't see a song or video to control."
    call = {"play": target.try_play_async, "next": target.try_skip_next_async,
            "previous": target.try_skip_previous_async}[action]
    words = {"play": "Playing.", "next": "Skipped.", "previous": "Going back."}
    return words[action] if await call() else "The app would not do that."


async def _browser() -> str | None:
    from winrt.windows.media.control import (
        GlobalSystemMediaTransportControlsSessionManager as Manager)

    manager = await Manager.request_async()
    for session in manager.get_sessions():
        app = session.source_app_user_model_id.lower()
        if any(b in app for b in ("chrome", "msedge", "firefox", "brave")):
            if session.get_playback_info().playback_status == PLAYING:
                return (await session.try_get_media_properties_async()).title
    return None


def browser_title() -> str | None:
    """Title of the video or song a browser is playing right now."""
    try:
        return asyncio.run(_browser())
    except Exception:
        return None


def control(action: str) -> str | None:
    """A reply, or None if Windows media controls are not available."""
    try:
        return asyncio.run(_run(action))
    except Exception:
        return None
