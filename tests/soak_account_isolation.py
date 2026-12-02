"""Offline soak for the production supervisor and real stdio MCP child sessions."""
import argparse
import asyncio
import json
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


def awake_time():
    if os.name != "nt":
        return time.monotonic()
    import ctypes
    ticks = ctypes.c_ulonglong()
    if not ctypes.windll.kernel32.QueryUnbiasedInterruptTime(ctypes.byref(ticks)):
        raise OSError("QueryUnbiasedInterruptTime failed")
    return ticks.value / 10_000_000


def child():
    from mcp.server.mcpserver import MCPServer
    from contextlib import asynccontextmanager
    page = None

    @asynccontextmanager
    async def lifespan(server):
        nonlocal page
        clip = os.getenv("STUDYFLOW_SOAK_CLIP")
        if not clip:
            yield {}
            return
        from playwright.async_api import async_playwright
        import base64
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(channel="msedge",headless=True)
            try:
                page = await browser.new_page()
                media = base64.b64encode(Path(clip).read_bytes()).decode("ascii")
                await page.set_content(f'<video muted loop src="data:video/mp4;base64,{media}"></video>')
                await page.evaluate("""async () => {
                    const video = document.querySelector('video');
                    window.presented = 0;
                    function count() {
                        window.presented++;
                        video.requestVideoFrameCallback(count);
                    }
                    video.requestVideoFrameCallback(count);
                    await video.play();
                }""")
                yield {}
            finally:
                await browser.close()

    server = MCPServer(name="studyflow-isolation-fixture", lifespan=lifespan)
    count = 0
    delay_next_poll = False
    pending_submission = False

    @server.tool()
    def setup_learning_accounts(accounts: list, browser_mode: str) -> dict:
        return {"first_login": {"results": [{"logged_in": True}]}}

    @server.tool()
    async def learning_batch_status() -> dict:
        nonlocal delay_next_poll
        if delay_next_poll:
            delay_next_poll = False
            await asyncio.sleep(18)
        return {"status": "running", "submit_attempted":pending_submission}

    @server.tool()
    async def browser_status(delay: float = 0, stall_poll: bool = False, exit_fixture: bool = False, mark_pending: bool = False) -> dict:
        nonlocal count, delay_next_poll, pending_submission
        if mark_pending:
            pending_submission = True
        if exit_fixture:
            os._exit(37)
        if stall_poll:
            delay_next_poll = True
        await asyncio.sleep(delay)
        count += 1
        result = {"count": count, "pid": os.getpid()}
        if page is not None:
            result["presented"] = await page.evaluate("window.presented")
        return result

    server.run()


async def verify_recovery(runner, target="slow-d", offline_seconds=0):
    loop = asyncio.get_running_loop()

    async def call(account, **kwargs):
        return await asyncio.to_thread(runner.parallel_account_tool, account, "browser_status", kwargs)

    async def wait_for(condition, timeout):
        async with asyncio.timeout(timeout):
            while not condition():
                await asyncio.sleep(.1)

    async def fault_cycle():
        original = (await call(target, stall_poll=True))["pid"]
        await wait_for(lambda: runner._states[target].get("consecutive_poll_timeouts",0)>0, 35)
        await wait_for(lambda: "consecutive_poll_timeouts" not in runner._states[target], 35)
        assert (await call(target))["pid"] == original
        try:
            await call(target, exit_fixture=True)
        except Exception:
            pass
        await wait_for(lambda: runner._states[target].get("worker_terminal"), 20)
        assert target not in runner._sessions
        assert runner._states[target]["status"] == "blocked"
        if offline_seconds:
            print(json.dumps({"event":"worker_disconnected","offline_seconds":offline_seconds}),flush=True)
            await asyncio.sleep(offline_seconds)
            assert target not in runner._sessions and runner._states[target].get("worker_terminal")
        runner.retry_parallel_account(target, browser_only=True)
        await wait_for(lambda: runner._states[target].get("status") == "running", 30)
        replacement = (await call(target))["pid"]
        assert replacement != original
        await call(target, mark_pending=True)
        await wait_for(lambda: runner._states[target].get("submit_attempted"), 15)
        try:
            await call(target, exit_fixture=True)
        except Exception:
            pass
        await wait_for(lambda: runner._states[target].get("worker_terminal"), 20)
        assert runner._states[target].get("submit_attempted")
        try:
            runner.retry_parallel_account(target, browser_only=True)
        except ValueError as exc:
            assert "Resolve pending review or submission" in str(exc)
        else:
            raise AssertionError("Unresolved write was admitted for recovery")
        return {"timed_out_poll_recovered_same_pid":original,"explicit_recovery_pid":replacement,
                "unknown_submission_restart_blocked":True}

    if offline_seconds:
        print(json.dumps(await fault_cycle()),flush=True)
        return

    cycle = asyncio.create_task(fault_cycle())
    try:
        samples = []
        processes = set()
        previous = loop.time()
        while not cycle.done():
            result = await call("healthy-b")
            now = loop.time()
            samples.append(now-previous)
            previous = now
            processes.add(result["pid"])
            await asyncio.sleep(.25)
        outcome = await cycle
        print(json.dumps({**outcome,"healthy_calls_during_recovery":len(samples),
                          "healthy_longest_gap":round(max(samples),3)}),flush=True)
        assert len(processes)==1 and max(samples)<2
    finally:
        cycle.cancel()
        await asyncio.gather(cycle,return_exceptions=True)


async def soak(seconds, recovery=False, local_hang=0, browser_video=False, offline_seconds=0):
    import mcp.client.stdio as stdio
    from chaoxing_learning_mcp import batch_runner as batch, course_tasks, parallel_runner as runner
    from chaoxing_learning_mcp import smtp_notifications as mail
    from contextlib import ExitStack

    ids = ("healthy-b", "healthy-c", "slow-d")
    all_ids = (*ids, "offline-e") if offline_seconds else ids
    native_params = stdio.StdioServerParameters
    def fixture_params(**kwargs):
        if browser_video:
            kwargs["env"]["STUDYFLOW_SOAK_CLIP"]=str(folder/"video.mp4")
        return native_params(**{**kwargs, "args": [str(Path(__file__).resolve()), "--child"]})

    reads = 0
    def local_status():
        nonlocal reads
        reads += 1
        if reads == 1 and local_hang:
            time.sleep(local_hang)
        elif reads % 3 == 1:
            time.sleep(4)
        return {"status":"running"}

    with ExitStack() as stack:
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        if os.name == "nt" and seconds >= 3600:
            import ctypes
            execution_state = ctypes.windll.kernel32.SetThreadExecutionState
            if not execution_state(0x80000001):
                raise OSError("Could not keep system awake for soak")
            stack.callback(execution_state, 0x80000000)
        if browser_video:
            import subprocess
            subprocess.run(["ffmpeg","-hide_banner","-loglevel","error","-f","lavfi","-i",
                            "testsrc=size=160x90:rate=15","-t","4","-pix_fmt","yuv420p",
                            str(folder/"video.mp4")],check=True)
        for obj, key, value in [
            (stdio,"StdioServerParameters",fixture_params),
            (runner,"_local_account","slow-a"),
            (course_tasks,"_accounts",{i:SimpleNamespace(username=i,password="",logged_in=False) for i in all_ids}),
            (mail,"_resolved_config",lambda aid: None),
            (mail,"notification_interval_seconds",lambda aid: 3600),
            (batch,"start_learning_batch",lambda *args: None),
            (batch,"learning_batch_status",local_status),
        ]:
            stack.enter_context(patch.object(obj,key,value))
        records = [dict(account_id=i,_browser_only=True) for i in all_ids]
        runner._records.update({r["account_id"]:r for r in records})
        runner._folder = folder
        supervisor = asyncio.create_task(runner._run_all(records,folder,1))
        try:
            async with asyncio.timeout(45):
                while not all(runner._states.get(i,{}).get("status")=="running" for i in all_ids):
                    await asyncio.sleep(.1)
            started=awake_time()
            deadline=started+seconds
            metrics={}
            async def probe(account):
                times=[awake_time()]
                wall_times=[time.monotonic()]
                read_timeouts=0
                from mcp.shared.exceptions import MCPError
                from mcp_types import REQUEST_TIMEOUT
                next_log=started+60
                pids=set()
                last=0
                frames=0
                frame_time=times[0]
                max_frame_gap=0
                while awake_time()<deadline:
                    delay=3 if account=="slow-d" else 0
                    try:
                        result=await runner._sessions[account]("browser_status",{"delay":delay})
                    except MCPError as exc:
                        if exc.code != REQUEST_TIMEOUT:
                            raise
                        read_timeouts += 1
                        print(json.dumps({"event":"read_timeout","account":account,"elapsed":awake_time()-started}),flush=True)
                        await asyncio.sleep(1)
                        continue
                    assert result["count"]>last
                    last=result["count"]
                    pids.add(result["pid"])
                    times.append(awake_time())
                    wall_times.append(time.monotonic())
                    if browser_video:
                        if result["presented"]>frames:
                            max_frame_gap=max(max_frame_gap,times[-1]-frame_time)
                            frame_time=times[-1]
                            frames=result["presented"]
                    if times[-1]>=next_log:
                        print(json.dumps({"event":"heartbeat","elapsed":int(times[-1]-started),
                              "account":account,"responses":last,"frames":frames,
                              "last_gap":round(times[-1]-times[-2],3)}),flush=True)
                        next_log=times[-1]+60
                    await asyncio.sleep(.25)
                gaps=[b-a for a,b in zip(times,times[1:])]
                metrics[account]=dict(completed=last,max_gap=round(max(gaps),3),
                                      p95_gap=round(statistics.quantiles(gaps,n=20)[18],3),
                                      worker_pids=sorted(pids),read_timeouts=read_timeouts,
                                      max_wall_gap=round(max(b-a for a,b in zip(wall_times,wall_times[1:])),3))
                if browser_video:
                    metrics[account].update(frames=frames,max_frame_gap=round(max(max_frame_gap,times[-1]-frame_time),3))

            runner._schedule_account({"account_id":"slow-a"},folder,1)
            jobs=[probe(i) for i in ids]
            if offline_seconds:
                jobs.append(verify_recovery(runner,"offline-e",offline_seconds))
            await asyncio.gather(*jobs)
            print(json.dumps(dict(seconds=seconds,local_reads=reads,local_hang=local_hang,accounts=metrics)),flush=True)
            if browser_video:
                assert all(m["frames"]>seconds*5 for m in metrics.values())
                assert all(metrics[i]["max_frame_gap"]<3 for i in ids[:2]), "healthy video stalled"
            assert all(len(m["worker_pids"])==1 for m in metrics.values())
            assert len({m["worker_pids"][0] for m in metrics.values()})==len(ids)
            assert all(metrics[i]["max_gap"]<2 for i in ids[:2]), "healthy workers stalled"
            if recovery:
                await verify_recovery(runner)
        finally:
            workers=list(runner._supervisor_tasks)
            for task in [supervisor,*workers]:
                task.cancel()
            await asyncio.gather(supervisor,*workers,return_exceptions=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--child",action="store_true")
    parser.add_argument("--seconds",type=int,default=300)
    parser.add_argument("--verify-recovery",action="store_true")
    parser.add_argument("--local-hang",type=int,default=0)
    parser.add_argument("--browser-video",action="store_true")
    parser.add_argument("--offline-seconds",type=int,default=0)
    args=parser.parse_args()
    if args.child:
        child()
    else:
        asyncio.run(soak(args.seconds,args.verify_recovery,args.local_hang,args.browser_video,args.offline_seconds))

