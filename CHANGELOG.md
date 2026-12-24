# Changelog

## 0.1.0 - 2026-12-23

First release of the rewrite.

- `spots` lists the sunspot groups in an SDO/HMI image as a table or JSON.
- `view` draws the disk, or a close-up of one group, in the terminal.
- `validate` compares detections with NOAA's region list.
- `rotation` measures the Sun's rotation from groups tracked across images.

The July 2025 script that this replaces drew a live ASCII picture from public JPEGs. Two of its three image URLs returned 404, and the picture was stretched into an oval. The live picture is gone: `view` draws the calibrated image that was measured, which is about four days old at best.
