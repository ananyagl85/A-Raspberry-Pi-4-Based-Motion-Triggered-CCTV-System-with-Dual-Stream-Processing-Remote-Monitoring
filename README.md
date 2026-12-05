# Raspberry Pi Smart CCTV Surveillance System

A motion-detection-based CCTV surveillance system developed using a Raspberry Pi 4 and an OV5647 camera module. The system captures video when motion is detected, converts recordings into MP4 format, and manages storage automatically.

It also includes a web-based dashboard for live camera monitoring, viewing recent recordings, checking motion and recording status, and monitoring available storage. A daily timeline generation script combines recorded clips with black intervals to provide a chronological overview of the day.

**Key Features:**
- Motion-triggered video recording
- 1080p video capture using H.264 encoding
- Automatic MP4 conversion and verification
- Storage monitoring and retention management
- Web-based CCTV dashboard
- Live camera snapshot streaming
- Daily timeline generation using FFmpeg

**Technologies Used:** Python, Raspberry Pi 4, Picamera2, OpenCV, Flask, FFmpeg, H.264, Linux.
