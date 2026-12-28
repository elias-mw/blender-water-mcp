"""Projects on disk, and Blender runs as jobs that can be watched and cancelled.

Every action starts its own background Blender, which opens the project's working file, acts, and writes
a new working file that replaces the old one only when all went well. A failed or cancelled run therefore
leaves the project as it was. Nothing is written outside the output folder.
"""
import asyncio
from dataclasses import dataclass, field
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import time
import uuid

from mcp.server.fastmcp.exceptions import ToolError

WORKER = Path(__file__).resolve().parent / "blender_worker.py"
CORE_SIDE = Path(__file__).resolve().parent / "blender_side.py"
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
MOST_JOBS = 2            # Blender runs at the same time
OLDEST_BLENDER = (5, 3)


def check_name(name, what="name"):
    if not NAME.fullmatch(name):
        raise ToolError(f"{what} '{name}' is not allowed. Use 1 to 64 letters, digits, '-' or '_', without a path or ending.")
    return name


@dataclass
class Job:
    id: str
    project: str | None
    action: str
    folder: Path
    state: str = "running"          # running, finished, failed, cancelled
    result: dict | None = None
    error: str = ""
    began: float = field(default_factory=time.time)
    ended: float | None = None
    process: asyncio.subprocess.Process | None = None
    task: asyncio.Task | None = None

    def describe(self):
        info = {"job_id": self.id, "project": self.project, "action": self.action, "state": self.state,
                "seconds": round((self.ended or time.time()) - self.began, 1)}
        try:
            done, total = json.loads((self.folder / "progress.json").read_text())
            info["progress"] = {"done": done, "total": total, "percent": round(100 * done / total)}
            if self.state == "running" and done:
                info["progress"]["estimated_seconds_left"] = round(info["seconds"] / done * (total - done))
        except (OSError, ValueError):
            pass
        if self.result is not None:
            info["result"] = self.result
        if self.error:
            info["error"] = self.error
        return info


class Hub:
    def __init__(self, output, blender, plugins, wait):
        self.output = Path(output).expanduser().resolve()
        self.output.mkdir(parents=True, exist_ok=True)
        self.state = self.output / ".blender-mcp"
        for name in ("projects", "jobs"):
            (self.state / name).mkdir(parents=True, exist_ok=True)
        self.blender, self.plugins, self.wait = blender, {p.name: p for p in plugins}, wait
        self.jobs, self.ready, self.setup = {}, False, asyncio.Lock()

    # ------------------------------------------------------------- projects

    def project(self, name):
        folder = self.state / "projects" / check_name(name, "Project")
        if not (folder / "scene.blend").is_file():
            raise ToolError(f"There is no project '{name}'. Existing projects: {self.projects() or 'none'}.")
        return folder

    def projects(self):
        return sorted(p.parent.name for p in (self.state / "projects").glob("*/scene.blend"))

    def running(self, project=None):
        return [j for j in self.jobs.values() if j.state == "running" and project in (None, j.project)]

    # -------------------------------------------------------------- Blender

    def environment(self):
        """Blender's own profile inside the output folder, so the person's settings are neither read nor changed."""
        profile = self.state / "profile"
        parts = {name: profile / name for name in ("config", "scripts", "extensions", "datafiles", "tmp", "home", "cache")}
        for path in parts.values():
            path.mkdir(parents=True, exist_ok=True)
        return {**os.environ, "HOME": str(parts["home"]), "XDG_CACHE_HOME": str(parts["cache"]),
                "XDG_CONFIG_HOME": str(parts["home"] / ".config"), "TMPDIR": str(parts["tmp"]),
                "BLENDER_USER_RESOURCES": str(profile), "BLENDER_USER_CONFIG": str(parts["config"]),
                "BLENDER_USER_SCRIPTS": str(parts["scripts"]), "BLENDER_USER_EXTENSIONS": str(parts["extensions"]),
                "BLENDER_USER_DATAFILES": str(parts["datafiles"])}

    async def _output_of(self, *arguments):
        try:
            process = await asyncio.create_subprocess_exec(
                self.blender, *arguments, env=self.environment(), stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        except OSError as error:
            raise ToolError(f"Blender could not be started from '{self.blender}': {error}. Set --blender.") from None
        text = (await process.communicate())[0].decode(errors="replace")
        return process.returncode, text

    async def prepare(self):
        """Once per start: check the Blender version and install the bundled plugins into the server's profile."""
        async with self.setup:
            if self.ready:
                return
            _, text = await self._output_of("--version")
            version = re.search(r"Blender (\d+)\.(\d+)", text)
            if not version or tuple(map(int, version.groups())) < OLDEST_BLENDER:
                raise ToolError(f"Blender 5.3 or newer is needed, but '{self.blender}' says: {text.strip()[:80]!r}.")
            with open(self.state / "setup.lock", "w") as lock:
                await asyncio.to_thread(fcntl.flock, lock, fcntl.LOCK_EX)
                record = self.state / "profile" / "installed.json"
                installed = json.loads(record.read_text()) if record.is_file() else {}
                for plugin in self.plugins.values():
                    print_ = hashlib.sha256(plugin.extension_zip.read_bytes()).hexdigest()
                    if installed.get(plugin.name) == print_:
                        continue
                    code, text = await self._output_of("--command", "extension", "install-file", "-r", "user_default",
                                                       "--enable", str(plugin.extension_zip))
                    if code:
                        raise ToolError(f"Installing {plugin.extension_zip.name} failed: {text.strip()[-400:]}")
                    installed[plugin.name] = print_
                    record.write_text(json.dumps(installed))
            self.ready = True

    async def start(self, plugin, action, arguments=None, project=None, open_file=None, save=True, after=None):
        """Start an action as a job. `after(result)` runs in the server once Blender has succeeded.

        open_file: None opens the project's working file, an empty text opens none.
        """
        await self.prepare()
        if project and self.running(project):
            job = self.running(project)[0]
            raise ToolError(f"Project '{project}' is busy with job {job.id} ({job.action}). Wait for it or cancel it.")
        if len(self.running()) >= MOST_JOBS:
            raise ToolError(f"{MOST_JOBS} Blender jobs are already running: {[j.id for j in self.running()]}. Wait or cancel one.")
        folder, lock = self.state / "projects" / project if project else None, None
        if folder:
            folder.mkdir(exist_ok=True)
            lock = open(folder / "lock", "w")
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                lock.close()
                raise ToolError(f"Project '{project}' is in use by another running copy of this server.") from None
        job = Job(uuid.uuid4().hex[:8], project, action, self.state / "jobs" / time.strftime("%Y%m%d-%H%M%S-"))
        job.folder = job.folder.with_name(job.folder.name + job.id)
        job.folder.mkdir()
        opened = folder / "scene.blend" if folder and open_file is None else open_file
        request = {"side": str(self.plugins[plugin].blender_side if plugin else CORE_SIDE), "action": action,
                   "arguments": arguments or {}, "save_to": str(folder / "next.blend") if folder and save else None,
                   "note_sides": [str(p.blender_side) for p in self.plugins.values()], "folder": str(job.folder)}
        (job.folder / "request.json").write_text(json.dumps(request))
        command = [self.blender, "--background", "--disable-autoexec", *([str(opened)] if opened else []),
                   "--python-exit-code", "3", "--python", str(WORKER), "--", str(job.folder / "request.json")]
        with open(job.folder / "log.txt", "wb") as log:
            job.process = await asyncio.create_subprocess_exec(
                *command, env=self.environment(), stdin=asyncio.subprocess.DEVNULL, stdout=log,
                stderr=asyncio.subprocess.STDOUT, start_new_session=True)
        self.jobs[job.id] = job
        job.task = asyncio.create_task(self._watch(job, folder, lock, request["save_to"], after))
        return job

    async def _watch(self, job, folder, lock, save_to, after):
        try:
            code = await job.process.wait()
            if job.state == "cancelled":
                return
            try:
                answer = json.loads((job.folder / "response.json").read_text())
            except (OSError, ValueError):
                lines = (job.folder / "log.txt").read_text(errors="replace").strip().splitlines()[-4:]
                answer = {"error": f"Blender stopped without an answer (exit code {code}). Last lines: {' | '.join(lines)}"}
            if "error" in answer:
                job.error, job.state = answer["error"], "failed"
                return
            if save_to:
                os.replace(save_to, folder / "scene.blend")
            job.result = answer["result"]
            if after:
                job.result = await asyncio.to_thread(after, job.result)
            job.state = "finished"
        except Exception as error:   # the job must never stay "running"
            job.error, job.state = str(error), "failed"
        finally:
            job.ended = time.time()
            try:
                if job.state != "finished" and folder:
                    (folder / "next.blend").unlink(missing_ok=True)
                    for plugin in self.plugins.values():
                        if plugin.clean_up:
                            plugin.clean_up(folder)
            except OSError as error:
                job.error = f"{job.error} Unfinished files could not be removed: {error}".strip()
            finally:
                if lock:
                    lock.close()

    async def call(self, *arguments, **options):
        """Run an action and give its result, or a job to look at later when it takes longer than the wait limit."""
        return await self.finish(await self.start(*arguments, **options))

    async def finish(self, job):
        await asyncio.wait([job.task], timeout=self.wait)
        if job.state == "running":
            return {**job.describe(), "note": "Still working. Ask job_status with this job_id for the result."}
        if job.state != "finished":
            raise ToolError(job.error or f"The job was {job.state}.")
        return job.result

    def job(self, job_id):
        if job_id not in self.jobs:
            raise ToolError(f"There is no job '{job_id}' in this session. Known jobs: {list(self.jobs) or 'none'}.")
        return self.jobs[job_id]

    async def cancel(self, job):
        if job.state != "running":
            raise ToolError(f"Job {job.id} is already {job.state}, so there is nothing to cancel.")
        job.state = "cancelled"
        # Blender ignores a polite request while it simulates. Killing is safe: the working file is replaced only at the end.
        try:
            if os.getpgid(job.process.pid) == job.process.pid:
                os.killpg(job.process.pid, signal.SIGKILL)     # with children, if "blender" is a start script
            else:
                job.process.kill()                             # some sandboxes give no process group of its own
        except ProcessLookupError:
            pass
        done, _ = await asyncio.wait([job.task], timeout=20)
        if not done:
            raise ToolError(f"Job {job.id} was told to stop, but Blender (process {job.process.pid}) is still running.")

    async def close(self):
        for job in self.running():
            await self.cancel(job)

    # --------------------------------------------------------------- output

    def picture_path(self, name, overwrite):
        return self._free(self.output / f"{check_name(name, 'File name')}.png", overwrite)

    def scene_path(self, name, overwrite):
        folder = self.output / check_name(name, "File name")
        if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
            raise ToolError(f"'{folder}' exists and is not a normal folder.")
        return self._free(folder / f"{name}.blend", overwrite)

    @staticmethod
    def _free(path, overwrite):
        if path.is_symlink() or path.is_dir():
            raise ToolError(f"'{path}' exists and is not a normal file.")
        if path.exists() and not overwrite:
            raise ToolError(f"'{path}' already exists. Choose another name, or set overwrite to true to replace it.")
        return path

    @staticmethod
    def deliver(made, path, overwrite):
        """Move a finished file into place. Without overwrite this cannot replace a file that appeared meanwhile."""
        path.parent.mkdir(parents=True, exist_ok=True)
        if overwrite:
            os.replace(made, path)
        else:
            try:
                os.link(made, path)
            except FileExistsError:
                raise RuntimeError(f"'{path}' appeared while working and was not replaced.") from None
            os.unlink(made)

    def copy_saved_folders(self, project, target):
        """Copy what a saved scene needs beside it, for example stored simulations."""
        size = 0
        for name in {n for p in self.plugins.values() for n in p.saved_folders}:
            source = project / name
            if (target / name).is_symlink():
                raise RuntimeError(f"'{target / name}' is a link and was not written to.")
            for item in sorted(source.iterdir()) if source.is_dir() else ():
                shutil.rmtree(target / name / item.name, ignore_errors=True)
                shutil.copytree(item, target / name / item.name)
                size += sum(f.stat().st_size for f in item.rglob("*") if f.is_file())
        return round(size / 1e6, 1)
