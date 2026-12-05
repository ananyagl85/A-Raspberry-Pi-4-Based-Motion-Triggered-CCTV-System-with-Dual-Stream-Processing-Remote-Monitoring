from picamera2 import Picamera2
from picamera2.encoders import H264Encoder
import cv2
import os
import shutil
import time
import subprocess
import traceback
import signal
import json
from datetime import datetime


# ============================================================
# SETTINGS
# ============================================================

STATUS_FILE = os.path.expanduser("~/CCTV_Development/cctv_status.json")
SNAPSHOT_FILE = os.path.expanduser("~/CCTV_Development/live_snapshot.jpg")

RECORD_FOLDER = os.path.expanduser(
    "~/Desktop/CCTV_Recordings"
)

RECORD_WIDTH = 1920
RECORD_HEIGHT =1080
FPS = 30
BITRATE = 8000000

# STORAGE MANAGEMENT

RETENTION_DAYS = 7

MIN_FREE_GB = 5

STORAGE_DRY_RUN = False

NO_MOTION_TIMEOUT = 20

MIN_CONTOUR_AREA = 2500

# Motion checking interval
FRAME_DELAY = 0.05


# ============================================================
# CREATE RECORDING DIRECTORY
# ============================================================

os.makedirs(
    RECORD_FOLDER,
    exist_ok=True
)


# ============================================================
# STORAGE MANAGEMENT
# ============================================================

def manage_storage(folder=RECORD_FOLDER, dry_run=None):

    if dry_run is None:
        dry_run = STORAGE_DRY_RUN

    print("\nChecking CCTV storage...")

    if not os.path.isdir(folder):
        print("Recording folder does not exist.")
        return

    now = time.time()

    retention_seconds = RETENTION_DAYS * 24 * 60 * 60
    minimum_free_bytes = MIN_FREE_GB * 1024 ** 3

    # Do not touch files modified in the last 10 minutes.
    SAFE_FILE_AGE = 10 * 60

    recordings = []

    # Find completed MP4 files only.
    with os.scandir(folder) as entries:

        for entry in entries:

            if not entry.is_file(follow_symlinks=False):
                continue

            if not entry.name.lower().endswith(".mp4"):
                continue

            try:
                stat = entry.stat(follow_symlinks=False)

                if stat.st_size <= 1024:
                    continue

                if now - stat.st_mtime < SAFE_FILE_AGE:
                    print("Skipping recently modified:", entry.name)
                    continue

                recordings.append({
                    "path": entry.path,
                    "name": entry.name,
                    "size": stat.st_size,
                    "mtime": datetime.strptime(
    entry.name[:19],
    "%Y-%m-%d_%H-%M-%S"
).timestamp()
                })

            except OSError as e:
                print("Could not inspect:", entry.name, e)

    recordings.sort(key=lambda item: item["mtime"])

    usage = shutil.disk_usage(folder)

    # Simulated free space also works during dry-run.
    simulated_free = usage.free

    deleted_paths = set()

    def remove_recording(item):

        nonlocal simulated_free

        if item["path"] in deleted_paths:
            return

        if dry_run:

            print("[DRY RUN] Would delete:", item["name"])

            deleted_paths.add(item["path"])
            simulated_free += item["size"]

        else:

            try:

                os.remove(item["path"])

                deleted_paths.add(item["path"])
                simulated_free += item["size"]

                print("Deleted:", item["name"])

            except OSError as e:

                print("Deletion failed:", item["name"], e)

    # --------------------------------------------------------
    # RULE 1: Remove recordings older than seven days.
    # --------------------------------------------------------

    for item in recordings:

        if now - item["mtime"] > retention_seconds:
            remove_recording(item)

    # --------------------------------------------------------
    # RULE 2: Protect minimum free space.
    # --------------------------------------------------------

    for item in recordings:

        if simulated_free >= minimum_free_bytes:
            break

        if item["path"] in deleted_paths:
            continue

        remove_recording(item)

    # --------------------------------------------------------
    # FINAL REPORT
    # --------------------------------------------------------

    print("\nCCTV STORAGE REPORT")

    print(
        "Current free space:",
        round(usage.free / 1024 ** 3, 2),
        "GB"
    )

    print(
        "Estimated free space after cleanup:",
        round(simulated_free / 1024 ** 3, 2),
        "GB"
    )

    print(
        "Files selected:",
        len(deleted_paths)
    )

    if simulated_free < minimum_free_bytes:
        print("WARNING: Cannot reach the 5 GB reserve.")

    if dry_run:
        print("\nDRY RUN: No files were deleted.")

    print("Storage check completed.\n")

# ============================================================
# CAMERA SETUP
# ============================================================

print("======================================")
print("          SMART MOTION CCTV")
print("======================================")
print("Starting camera...")

picam2 = Picamera2()

config = picam2.create_video_configuration(

    main={
        "size": (
            RECORD_WIDTH,
            RECORD_HEIGHT
        ),
        "format": "RGB888"
    },

    lores={
        "size": (
            320,
            240
        ),
        "format": "YUV420"
    },

    controls={
        "FrameDurationLimits": (
            33333,
            33333
        )
    }
)

picam2.configure(config)

picam2.start()
manage_storage()

time.sleep(2)

print("Camera started")


# ============================================================
# STATE
# ============================================================
shutdown_requested = False

def handle_shutdown(signum, frame):
    global shutdown_requested

    print("\nShutdown signal received.")
    shutdown_requested = True


signal.signal(signal.SIGTERM, handle_shutdown)
signal.signal(signal.SIGINT, handle_shutdown)

recording = False

encoder = None

h264_file = None

mp4_file = None


last_motion_time = 0
motion_detected = False

def write_dashboard_status():
    data = {
        "motion": bool(motion_detected),
        "recording": bool(recording)
    }
    temporary = STATUS_FILE + ".tmp"
    try:
        with open(temporary, "w") as f:
            json.dump(data, f)
        os.replace(temporary, STATUS_FILE)
    except OSError as e:
        print("Dashboard status update failed:", e)

write_dashboard_status()


# ============================================================
# INITIAL MOTION FRAME
# ============================================================

previous_frame = picam2.capture_array(
    "lores"
)

previous_frame = cv2.cvtColor(
    previous_frame,
    cv2.COLOR_YUV2GRAY_I420
)

previous_frame = cv2.GaussianBlur(
    previous_frame,
    (21, 21),
    0
)


# ============================================================
# MOTION DETECTION
# ============================================================

def detect_motion():

    global previous_frame

    current_frame = picam2.capture_array(
        "lores"
    )

    current_frame = cv2.cvtColor(
        current_frame,
        cv2.COLOR_YUV2GRAY_I420
    )

    current_frame = cv2.GaussianBlur(
        current_frame,
        (21, 21),
        0
    )

    difference = cv2.absdiff(
        previous_frame,
        current_frame
    )

    threshold = cv2.threshold(
        difference,
        25,
        255,
        cv2.THRESH_BINARY
    )[1]

    threshold = cv2.dilate(
        threshold,
        None,
        iterations=2
    )

    contours, _ = cv2.findContours(
        threshold,
        cv2.RETR_EXTERNAL,
        cv2.CHAIN_APPROX_SIMPLE
    )

    motion = False

    for contour in contours:

        if cv2.contourArea(contour) >= MIN_CONTOUR_AREA:

            motion = True

            break

    previous_frame = current_frame.copy()

    return motion


# ============================================================
# START RECORDING
# ============================================================

def start_recording():

    global recording
    global encoder
    global h264_file
    global mp4_file
    global last_motion_time

    # Safety check
    if recording:
        return

    # Include microseconds so filenames can NEVER collide.
    timestamp = datetime.now().strftime(
        "%Y-%m-%d_%H-%M-%S_%f"
    )

    h264_file = os.path.join(
        RECORD_FOLDER,
        timestamp + ".h264"
    )

    mp4_file = os.path.join(
        RECORD_FOLDER,
        timestamp + ".mp4"
    )

    print()
    print("======================================")
    print("MOTION DETECTED")
    print("STARTING RECORDING")
    print("======================================")
    print("H264:", h264_file)

    # Create a completely fresh encoder
    # for every event.
    encoder = H264Encoder(
        bitrate=BITRATE
    )

    picam2.start_recording(
        encoder,
        h264_file
    )

    recording = True

    last_motion_time = time.monotonic()

    print("RECORDING ACTIVE")


# ============================================================
# STOP RECORDING
# ============================================================

def stop_recording():

    global recording
    global encoder
    global h264_file
    global mp4_file
    global last_motion_time

    if not recording:
        return

    print()
    print("NO MOTION FOR 10 SECONDS")
    print("STOPPING RECORDING...")

    # IMPORTANT: use stop_encoder(), NOT stop_recording().
    # picam2.stop_recording() also stops the camera itself,
    # which freezes capture_array() forever on the next loop
    # iteration and prevents any future recordings from starting.
    # stop_encoder() stops only the H264 encoder and leaves the
    # camera running so motion detection keeps working.
    picam2.stop_encoder(
        encoder
    )

    recording = False

    # Give filesystem a moment to finish writing.
    time.sleep(0.3)

    # --------------------------------------------------------
    # Convert H264 -> MP4
    # --------------------------------------------------------

    
    # --------------------------------------------------------
    # Convert H264 -> MP4
    # --------------------------------------------------------

    if (
        h264_file
        and os.path.exists(h264_file)
        and os.path.getsize(h264_file) > 0
    ):

        print("Converting to MP4...")

        command = [
            "ffmpeg",
            "-y",
            "-fflags",
            "+genpts",
            "-framerate",
            str(FPS),
            "-i",
            h264_file,
            "-c:v",
            "copy",
            "-movflags",
            "+faststart",
            mp4_file
        ]

        result = subprocess.run(
            command,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True
        )

        if result.returncode == 0:

            print("FFmpeg conversion completed.")
            print("Verifying MP4 file...")

            verification = subprocess.run(
                [
                    "ffprobe",
                    "-v", "error",
                    "-select_streams", "v:0",
                    "-show_entries",
                    "stream=codec_name,width,height",
                    "-of", "csv=p=0",
                    mp4_file
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True
            )

            video_info = verification.stdout.strip()
            codec = video_info.split(",")[0].strip().lower()

            mp4_valid = (
                verification.returncode == 0
                and os.path.exists(mp4_file)
                and os.path.getsize(mp4_file) > 1024
                and codec == "h264"
            )

            if mp4_valid:

                print()
                print("======================================")
                print("MP4 VERIFIED SUCCESSFULLY")
                print("Video information:", video_info)
                print("RECORDING SAVED:", mp4_file)
                print("======================================")

                # Delete H264 only after MP4 verification.
                try:
                    os.remove(h264_file)
                    print("Temporary H264 file deleted.")

                except OSError as e:
                    print("Could not delete temporary H264:", e)

            else:

                print("MP4 VERIFICATION FAILED.")
                print("Original H264 file preserved.")
                print("Verification details:", verification.stderr)

                # Remove only the failed MP4 output.
                try:
                    if os.path.exists(mp4_file):
                        os.remove(mp4_file)
                except OSError as e:
                    print("Could not remove incomplete MP4:", e)

        else:

            print("FFMPEG ERROR:")
            print(result.stderr)
            print("Original H264 file preserved.")

            # Remove only the failed MP4 output.
            try:
                if os.path.exists(mp4_file):
                    os.remove(mp4_file)
            except OSError as e:
                print("Could not remove incomplete MP4:", e)

    else:

        print("WARNING: H264 file was not created.")



    # --------------------------------------------------------
    # RESET EVERYTHING
    # --------------------------------------------------------

    encoder = None

    h264_file = None

    mp4_file = None

    last_motion_time = 0

    print()
    print("CCTV WATCHING FOR MOTION")
    print()


# ============================================================
# MAIN LOOP
# ============================================================

print()
print("======================================")
print("CCTV WATCHING FOR MOTION")
print("======================================")
print()


last_storage_check = time.monotonic()
last_snapshot_time = 0

try:

    while not shutdown_requested:

        if time.monotonic() - last_snapshot_time >= 0.2:
            try:
                frame = picam2.capture_array("main")
                frame = cv2.resize(frame, (320, 180))
                ok, jpg = cv2.imencode(
                    ".jpg", frame,
                    [cv2.IMWRITE_JPEG_QUALITY, 50]
                )
                if ok:
                    temp_snapshot = SNAPSHOT_FILE + ".tmp"
                    with open(temp_snapshot, "wb") as f:
                        f.write(jpg.tobytes())
                    os.replace(temp_snapshot, SNAPSHOT_FILE)
                last_snapshot_time = time.monotonic()
            except Exception as e:
                print("Snapshot update failed:", e)

        try:
	    # AUTOMATIC STORAGE CHECK EVERY 24 HOURS
            if time.monotonic() - last_storage_check >= 86400:

                print("\nRunning daily storage cleanup...")
                manage_storage()
                last_storage_check = time.monotonic()

            motion = detect_motion()
            motion_detected = motion
            write_dashboard_status()

            # ====================================================
            # MOTION FOUND
            # ====================================================

            if motion:

                last_motion_time = time.monotonic()

                print(
                    "MOTION DETECTED"
                )

                if not recording:

                    start_recording()

            # ====================================================
            # NO MOTION
            # ====================================================

            elif recording:

                elapsed = (
                    time.monotonic()
                    - last_motion_time
                )

                if elapsed >= NO_MOTION_TIMEOUT:

                    stop_recording()

        except Exception as loop_error:

            # Catch per-iteration errors so one bad frame/encoder
            # hiccup doesn't silently freeze the whole CCTV loop.
            print(
                "LOOP ERROR:",
                loop_error
            )

            traceback.print_exc()

        time.sleep(
            FRAME_DELAY
        )


# ============================================================
# SAFE SHUTDOWN
# ============================================================

finally:

    print()
    print("Stopping CCTV safely...")

    if recording:

        try:
            stop_recording()

        except Exception as e:
            print("Error while stopping recording:", e)
            traceback.print_exc()

    try:
        picam2.stop()

    except Exception as e:
        print("Camera shutdown warning:", e)

    print("Camera stopped.")
