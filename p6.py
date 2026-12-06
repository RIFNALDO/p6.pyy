import math
import sys
import cv2
import mediapipe as mp
import numpy as np

# ==============================
# Library Import Error Handling
# ==============================
try:
    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
except ImportError as exc:
    print(f"Missing pycaw/comtypes dependency: {exc}")
    print("Install with: pip install pycaw comtypes")
    sys.exit(1)

try:
    import screen_brightness_control as sbc
except ImportError as exc:
    print(f"Missing screen-brightness-control dependency: {exc}")
    print("Install with: pip install screen-brightness-control")
    sys.exit(1)

# ==============================
# Configuration Constants
# ==============================
CAMERA_INDEX = 0
CAMERA_WIDTH = 640
CAMERA_HEIGHT = 480

MIN_HAND_DIST = 25.0   # Minimum thumb-to-index distance in pixels
MAX_HAND_DIST = 240.0  # Maximum thumb-to-index distance in pixels

# Visual bar coordinates (x1, y1, x2, y2)
VOL_BAR = (50, 150, 85, 400)
BRT_BAR = (130, 150, 165, 400)


def init_audio_volume():
    """Initializes Pycaw master volume interface and returns (volume_obj, min_db, max_db)."""
    try:
        devices = AudioUtilities.GetSpeakers()
        interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        volume = interface.QueryInterface(IAudioEndpointVolume)
        min_vol, max_vol, _ = volume.GetVolumeRange()
        return volume, float(min_vol), float(max_vol)
    except Exception as exc:
        print(f"Warning: Could not initialize audio volume control ({exc}).")
        return None, -65.0, 0.0


def get_initial_brightness():
    """Reads current screen brightness percentage safely."""
    try:
        current = sbc.get_brightness(display=0)
        if isinstance(current, list) and current:
            return int(max(0, min(100, current[0])))
        if isinstance(current, (int, float)):
            return int(max(0, min(100, current)))
    except Exception as exc:
        print(f"Warning: Could not read initial screen brightness ({exc}).")
    return 50


def draw_vertical_meter(img, bar_coords, level_percent, color, label):
    """Draws an outline bar, filled level rectangle, and percentage text."""
    x1, y1, x2, y2 = bar_coords
    clamped_pct = int(max(0, min(100, level_percent)))
    fill_y = int(np.interp(clamped_pct, [0, 100], [y2, y1]))

    # Outer frame
    cv2.rectangle(img, (x1, y1), (x2, y2), color, 2)
    # Filled level
    cv2.rectangle(img, (x1, fill_y), (x2, y2), color, cv2.FILLED)
    # Label & percentage
    cv2.putText(
        img,
        f"{label}: {clamped_pct}%",
        (max(10, x1 - 20), y2 + 35),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.65,
        color,
        2,
    )


def main():
    volume_ctrl, min_vol, max_vol = init_audio_volume()
    current_vol_pct = 50
    current_brt_pct = get_initial_brightness()

    mp_hands = mp.solutions.hands
    hands = mp_hands.Hands(
        static_image_mode=False,
        max_num_hands=2,
        min_detection_confidence=0.7,
        min_tracking_confidence=0.7,
    )
    mp_draw = mp.solutions.drawing_utils

    cap = cv2.VideoCapture(CAMERA_INDEX)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, CAMERA_WIDTH)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, CAMERA_HEIGHT)

    if not cap.isOpened():
        print("Error: Could not access the webcam. Check camera permissions or index.")
        sys.exit(1)

    print("Gesture Volume & Brightness Controller running. Press 'q' to quit.")
    print("Right hand: Thumb-Index distance -> Volume | Left hand: Thumb-Index distance -> Brightness")

    try:
        while True:
            success, img = cap.read()
            if not success:
                print("Error: Failed to read frame from webcam.")
                break

            # Mirror frame horizontally for natural gesture interaction
            img = cv2.flip(img, 1)
            h, w, _ = img.shape

            img_rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
            results = hands.process(img_rgb)

            if results.multi_hand_landmarks and results.multi_handedness:
                for hand_landmarks, hand_info in zip(
                    results.multi_hand_landmarks, results.multi_handedness
                ):
                    hand_label = hand_info.classification[0].label  # "Left" or "Right"

                    mp_draw.draw_landmarks(
                        img,
                        hand_landmarks,
                        mp_hands.HAND_CONNECTIONS,
                    )

                    thumb_tip = hand_landmarks.landmark[mp_hands.HandLandmark.THUMB_TIP]
                    index_tip = hand_landmarks.landmark[mp_hands.HandLandmark.INDEX_FINGER_TIP]

                    thumb_pos = (int(thumb_tip.x * w), int(thumb_tip.y * h))
                    index_pos = (int(index_tip.x * w), int(index_tip.y * h))

                    distance = math.hypot(
                        index_pos[0] - thumb_pos[0], index_pos[1] - thumb_pos[1]
                    )

                    # Highlight thumb tip, index tip, and connecting line
                    cv2.circle(img, thumb_pos, 9, (255, 0, 255), cv2.FILLED)
                    cv2.circle(img, index_pos, 9, (255, 0, 255), cv2.FILLED)
                    cv2.line(img, thumb_pos, index_pos, (0, 255, 255), 3)

                    pct = int(
                        np.interp(distance, [MIN_HAND_DIST, MAX_HAND_DIST], [0, 100])
                    )

                    if hand_label == "Right":
                        current_vol_pct = pct
                        if volume_ctrl is not None:
                            try:
                                target_db = float(
                                    np.interp(pct, [0, 100], [min_vol, max_vol])
                                )
                                volume_ctrl.SetMasterVolumeLevel(target_db, None)
                            except Exception as exc:
                                print(f"Warning: Volume update failed ({exc}).")

                    elif hand_label == "Left":
                        current_brt_pct = pct
                        try:
                            sbc.set_brightness(current_brt_pct)
                        except Exception as exc:
                            print(f"Warning: Brightness update failed ({exc}).")

            # Draw real-time visual feedback meters
            draw_vertical_meter(img, VOL_BAR, current_vol_pct, (255, 120, 0), "Vol")
            draw_vertical_meter(img, BRT_BAR, current_brt_pct, (0, 220, 100), "Brt")

            cv2.imshow("Gesture Volume and Brightness Controller", img)

            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
    finally:
        cap.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()