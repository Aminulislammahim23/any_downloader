"""Stream ffmpeg output while it is being produced.

Inputs arrive through pipes that we feed ourselves (see media.py for why), so
the media never touches the disk. Guarantees:
  * the generator either yields a complete file or raises. If a source breaks,
    ffmpeg is killed rather than allowed to finish a truncated file;
  * leaving the generator in any way kills ffmpeg and removes its temp directory.
"""

import asyncio
import logging
import os
import shutil
import tempfile
from collections.abc import AsyncIterator
from contextlib import aclosing

from .extract import kill_group
from .media import READ_SIZE, Media, MediaError, request_headers

log = logging.getLogger("app.ffmpeg")

# MP4 normally needs to seek back and write its index last; fragmented MP4 is
# the variant that can be written to a pipe.
_FRAGMENTED = ["-movflags", "frag_keyframe+empty_moov+default_base_moof", "-f", "mp4"]

OUTPUT_ARGS = {
    "m4a": ["-map", "0:a:0", "-vn", "-c:a", "copy", *_FRAGMENTED],
    "m4a-transcode": ["-map", "0:a:0", "-vn", "-c:a", "aac", "-b:a", "160k", *_FRAGMENTED],
    "mp3": [
        "-map", "0:a:0", "-vn", "-c:a", "libmp3lame", "-b:a", "192k", "-write_xing", "0",
        "-f", "mp3",
    ],
}  # fmt: skip


def merge_args(has_second_input: bool) -> list[str]:
    audio = "1:a:0" if has_second_input else "0:a:0?"
    return ["-map", "0:v:0", "-map", audio, "-c", "copy", *_FRAGMENTED]


async def _pipe_writer(fd: int) -> asyncio.StreamWriter:
    loop = asyncio.get_running_loop()
    transport, protocol = await loop.connect_write_pipe(
        asyncio.streams.FlowControlMixin, os.fdopen(fd, "wb", 0)
    )
    return asyncio.StreamWriter(transport, protocol, None, loop)


async def _feed(media: Media, writer: asyncio.StreamWriter, proc) -> None:
    try:
        async with aclosing(media.read()) as blocks:
            async for block in blocks:
                writer.write(block)
                await writer.drain()
    except (BrokenPipeError, ConnectionResetError):
        pass  # ffmpeg is gone; its exit code says whether that's a problem
    except BaseException:
        kill_group(proc)  # before the pipe closes, or it would look like a clean EOF
        raise
    finally:
        writer.close()


async def _tail(reader: asyncio.StreamReader) -> bytes:
    tail = b""
    while block := await reader.read(4096):
        tail = (tail + block)[-4096:]
    return tail


async def run_ffmpeg(inputs: list[Media | dict], output: list[str]) -> AsyncIterator[bytes]:
    """`inputs`: Media is piped in; a raw (HLS) stream dict is opened by ffmpeg."""
    tmp = tempfile.mkdtemp(prefix="ffmpeg-")
    read_fds: list[int] = []
    write_fds: list[int] = []
    tasks: list[asyncio.Task] = []
    proc = None
    try:
        args = ["-hide_banner", "-loglevel", "error", "-nostdin"]
        for item in inputs:
            if isinstance(item, Media):
                r, w = os.pipe()
                read_fds.append(r)
                write_fds.append(w)
                args += ["-i", f"pipe:{r}"]
            else:
                headers = "".join(f"{k}: {v}\r\n" for k, v in request_headers(item).items())
                args += ["-protocol_whitelist", "https,tls,tcp,crypto", "-rw_timeout", "30000000"]
                args += ["-headers", headers, "-i", item["url"]]
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg", *args, *output, "pipe:1",
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            pass_fds=read_fds,
            start_new_session=True,
            cwd=tmp,
        )  # fmt: skip
        while read_fds:
            os.close(read_fds.pop())
        errors = asyncio.create_task(_tail(proc.stderr))
        tasks.append(errors)
        feeders = []
        for media in (m for m in inputs if isinstance(m, Media)):
            writer = await _pipe_writer(write_fds.pop(0))
            feeders.append(asyncio.create_task(_feed(media, writer, proc)))
            tasks.append(feeders[-1])

        while block := await proc.stdout.read(READ_SIZE):
            yield block

        code = await proc.wait()
        failed = [t.exception() for t in feeders if t.done() and not t.cancelled()]
        if reason := next((e for e in failed if e), None):
            raise MediaError(f"source failed during ffmpeg run: {reason!r}")
        if code != 0:
            raise MediaError(f"ffmpeg exited with {code}: {(await errors).decode('utf-8', 'replace')}")
    finally:
        if proc and proc.returncode is None:
            kill_group(proc)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        for fd in (*read_fds, *write_fds):
            os.close(fd)
        if proc:
            # asyncio's wait() blocks until the output pipes hit EOF, which never
            # happens while a full buffer has reading paused. Drain them first.
            for reader in (proc.stdout, proc.stderr):
                while await reader.read(READ_SIZE):
                    pass
            await proc.wait()
        shutil.rmtree(tmp, ignore_errors=True)
