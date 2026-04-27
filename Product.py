import cv2
import mediapipe as mp
import numpy as np
import matplotlib.pyplot as plt
import sqlite3
import datetime
import os
import uuid
import ttkbootstrap as ttk
from ttkbootstrap.constants import *
from PIL import Image, ImageTk
from fpdf import FPDF
import tkinter.messagebox as messagebox
import logging
import tkinter as tk
from tkinter.scrolledtext import ScrolledText

# Set up basic logging.
logging.basicConfig(level=logging.INFO)

# ----------------- Global Constants -----------------
REFERENCE_IMAGES = {
    "Squat": "squat_ref.png",
    "Arm Curl": "arm_curl_ref.png",
    "Sit-up": "situp_ref.png",
    "Shoulder Press": "shoulder_press_ref.png"
}

# Font definitions used for styling
TITLE_FONT = ("Helvetica", 24, "bold")
LABEL_FONT = ("Helvetica", 20)
BUTTON_FONT = ("Helvetica", 20)
REP_FONT = ("Helvetica", 28, "bold")
FEEDBACK_FONT = ("Helvetica", 28, "bold")

# ----------------- Utility Function -----------------
def calc_angle(a, b, c):
    a = np.array(a)
    b = np.array(b)
    c = np.array(c)
    radians = np.arctan2(c[1] - b[1], c[0] - b[0]) - np.arctan2(a[1] - b[1], a[0] - b[0])
    angle = np.abs(radians * 180.0 / np.pi)
    if angle > 180.0:
        angle = 360 - angle
    return angle

# ----------------- Database Manager -----------------
class DatabaseManager:
    DB_NAME = "exercise_tracker.db"

    @staticmethod
    def init_db():
        conn = sqlite3.connect(DatabaseManager.DB_NAME)
        c = conn.cursor()
        c.execute('''
        CREATE TABLE IF NOT EXISTS sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT,
            exercise TEXT,
            reps INTEGER,
            date TEXT,
            session_data TEXT,
            graph_path TEXT
        )
        ''')
        c.execute('''
        CREATE TABLE IF NOT EXISTS users (
            username TEXT PRIMARY KEY
        )
        ''')
        conn.commit()
        conn.close()

    @staticmethod
    def alter_sessions_table():
        conn = sqlite3.connect(DatabaseManager.DB_NAME)
        c = conn.cursor()
        try:
            c.execute("ALTER TABLE sessions ADD COLUMN graph_path TEXT")
            conn.commit()
        except sqlite3.OperationalError as e:
            logging.info("ALTER TABLE: " + str(e))
        conn.close()

    @staticmethod
    def save_session_data(username, exercise, reps, session_summary, graph_path):
        now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn = sqlite3.connect(DatabaseManager.DB_NAME)
        c = conn.cursor()
        c.execute('''
            INSERT INTO sessions (username, exercise, reps, date, session_data, graph_path)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (username, exercise, reps, now, session_summary, graph_path))
        conn.commit()
        conn.close()

    @staticmethod
    def get_sessions(username, start_date=None):
        conn = sqlite3.connect(DatabaseManager.DB_NAME)
        c = conn.cursor()
        if start_date:
            start_date_str = start_date.strftime("%Y-%m-%d %H:%M:%S")
            c.execute(
                "SELECT id, username, exercise, reps, date, session_data, graph_path FROM sessions WHERE username=? AND date >= ? ORDER BY date",
                (username, start_date_str))
        else:
            c.execute(
                "SELECT id, username, exercise, reps, date, session_data, graph_path FROM sessions WHERE username=? ORDER BY date",
                (username,))
        records = c.fetchall()
        conn.close()
        return records

# ----------------- Report Generator -----------------
class ReportGenerator:
    @staticmethod
    @staticmethod
    def plot_viz(exercise, frames, left_angles, right_angles, body_angles):
        if not frames or (exercise in ["Squat", "Arm Curl", "Shoulder Press"] and (
                len(frames) != len(left_angles) or len(frames) != len(right_angles))) or \
                (exercise == "Sit-up" and len(frames) != len(body_angles)):
            logging.warning("Insufficient data to generate plot.")
            return ""

        graph_folder = "graphs"
        if not os.path.exists(graph_folder):
            os.makedirs(graph_folder)
        # Save the file with an absolute path.
        graph_filename = os.path.join(graph_folder, f"graph_{uuid.uuid4().hex}.png")
        graph_filename = os.path.abspath(graph_filename)

        fig, ax = plt.subplots()
        if exercise == "Squat":
            ax.plot(frames, left_angles, '-', color='red', label='Left Knee Angle')
            ax.plot(frames, right_angles, '-', color='blue', label='Right Knee Angle')
            ax.axhline(y=140, color='g', linestyle='--')
            ax.legend(loc='center left')
            ax.set_xlabel('Frames')
            ax.set_ylabel('Angle')
        elif exercise == "Arm Curl":
            ax.plot(frames, left_angles, '-', color='red', label='Left Arm Angle')
            ax.plot(frames, right_angles, '-', color='blue', label='Right Arm Angle')
            ax.axhline(y=30, color='g', linestyle='--')
            ax.legend(loc='center left')
            ax.set_xlabel('Frames')
            ax.set_ylabel('Angle')
        elif exercise == "Sit-up":
            ax.plot(frames, body_angles, '-', color='red', label='Body Angle')
            ax.axhline(y=40, color='g', linestyle='--')
            ax.set_xlabel('Frames')
            ax.set_ylabel('Angle')
        elif exercise == "Shoulder Press":
            ax.plot(frames, left_angles, '-', color='red', label='Left Elbow Angle')
            ax.plot(frames, right_angles, '-', color='blue', label='Right Elbow Angle')
            ax.axhline(y=160, color='g', linestyle='--')
            ax.legend(loc='center left')
            ax.set_xlabel('Frames')
            ax.set_ylabel('Angle')
        else:
            plt.close(fig)
            return ""
        # Save the figure (do not call plt.show() so the file remains available)
        fig.savefig(graph_filename)
        plt.close(fig)
        logging.info("Graph saved at: " + graph_filename)
        return graph_filename

    @staticmethod
    def generate_pdf_report(username, time_range="Lifetime", include_details=True, include_graph=True):
        pdf = FPDF()
        pdf.set_auto_page_break(auto=True, margin=15)
        pdf.add_page()
        pdf.set_font("Arial", "B", 24)
        pdf.cell(0, 10, f"Exercise Report for {username}", ln=1, align='C')
        pdf.ln(10)

        now = datetime.datetime.now()
        if time_range == "Past Hour":
            start_date = now - datetime.timedelta(hours=1)
        elif time_range == "Past Day":
            start_date = now - datetime.timedelta(days=1)
        elif time_range == "Past 3 Days":
            start_date = now - datetime.timedelta(days=3)
        elif time_range == "Past Week":
            start_date = now - datetime.timedelta(weeks=1)
        elif time_range == "Past Month":
            start_date = now - datetime.timedelta(days=30)
        else:
            start_date = None

        records = DatabaseManager.get_sessions(username, start_date)
        if not records:
            messagebox.showinfo("No Data",
                                f"No exercise records found for user '{username}' in the selected time range.")
            return

        from collections import defaultdict
        sessions_by_day = defaultdict(list)
        for rec in records:
            session_id, uname, exercise_rec, reps, date_str, session_data, graph_path = rec
            day = date_str.split(" ")[0]
            sessions_by_day[day].append(rec)

        for day in sorted(sessions_by_day.keys()):
            pdf.add_page()
            pdf.set_font("Arial", "B", 22)
            pdf.cell(0, 10, f"Date: {day}", ln=1)
            pdf.ln(5)
            for rec in sessions_by_day[day]:
                session_id, uname, exercise_rec, reps, date_str, session_data, graph_path = rec
                pdf.set_font("Arial", "B", 20)
                pdf.cell(0, 10, f"Session ID: {session_id}", ln=1)
                pdf.set_font("Arial", "", 20)
                pdf.cell(0, 10, f"Exercise: {exercise_rec}", ln=1)
                pdf.cell(0, 10, f"Reps Completed: {reps}", ln=1)
                pdf.cell(0, 10, f"Time: {date_str.split(' ')[1]}", ln=1)
                pdf.ln(2)
                pdf.set_font("Arial", "I", 18)
                if include_details:
                    summary_to_include = session_data
                else:
                    summary_to_include = session_data.split("\n\n")[0]
                pdf.multi_cell(0, 10, f"Session Summary:\n{summary_to_include}", border=1)
                pdf.ln(3)
                if include_graph and graph_path and os.path.exists(graph_path):
                    try:
                        effective_width = pdf.w - pdf.l_margin - pdf.r_margin
                        img = Image.open(graph_path)
                        orig_width, orig_height = img.size
                        new_height = (orig_height / orig_width) * effective_width
                        available_space = pdf.h - pdf.get_y() - pdf.b_margin
                        if available_space < new_height + 10:
                            pdf.add_page()
                        pdf.image(graph_path, x=pdf.l_margin, y=pdf.get_y(), w=effective_width)
                        pdf.ln(new_height + 10)
                    except Exception as e:
                        logging.error("Error inserting image into PDF: " + str(e))
                pdf.ln(5)

        from tkinter import filedialog
        file_path = filedialog.asksaveasfilename(
            defaultextension=".pdf",
            filetypes=[("PDF files", "*.pdf")],
            title=f"Save Report As for {username}"
        )
        if not file_path:
            return
        pdf.output(file_path)
        messagebox.showinfo("Report Saved", f"Report saved as {file_path}")

# ----------------- Exercise Session -----------------
class ExerciseSession:
    def __init__(self, exercise, max_reps):
        self.exercise = exercise
        self.max_reps = max_reps
        self.counter = 0
        self.frame_count = 0
        self.frames = []
        self.left_angles = []
        self.right_angles = []
        self.body_angles = []
        self.state = 'Down'
        self.feedback = ''
        self.halfway = False
        self.range_flag = True
        self.stop_exercise = False

    def process_frame(self, detection):
        if self.exercise == "Squat":
            self.recognise_squat(detection)
        elif self.exercise == "Arm Curl":
            self.recognise_curl(detection)
        elif self.exercise == "Sit-up":
            self.recognise_situp(detection)
        elif self.exercise == "Shoulder Press":
            self.recognise_shoulder_press(detection)

    def recognise_squat(self, detection):
        try:
            landmarks = detection.pose_landmarks.landmark
            left_hip = [landmarks[mp.solutions.pose.PoseLandmark.LEFT_HIP.value].x,
                        landmarks[mp.solutions.pose.PoseLandmark.LEFT_HIP.value].y]
            left_knee = [landmarks[mp.solutions.pose.PoseLandmark.LEFT_KNEE.value].x,
                         landmarks[mp.solutions.pose.PoseLandmark.LEFT_KNEE.value].y]
            left_heel = [landmarks[mp.solutions.pose.PoseLandmark.LEFT_HEEL.value].x,
                         landmarks[mp.solutions.pose.PoseLandmark.LEFT_HEEL.value].y]
            right_hip = [landmarks[mp.solutions.pose.PoseLandmark.RIGHT_HIP.value].x,
                         landmarks[mp.solutions.pose.PoseLandmark.RIGHT_HIP.value].y]
            right_knee = [landmarks[mp.solutions.pose.PoseLandmark.RIGHT_KNEE.value].x,
                          landmarks[mp.solutions.pose.PoseLandmark.RIGHT_KNEE.value].y]
            right_heel = [landmarks[mp.solutions.pose.PoseLandmark.RIGHT_HEEL.value].x,
                          landmarks[mp.solutions.pose.PoseLandmark.RIGHT_HEEL.value].y]
            left_shoulder = [landmarks[mp.solutions.pose.PoseLandmark.LEFT_SHOULDER.value].x,
                             landmarks[mp.solutions.pose.PoseLandmark.LEFT_SHOULDER.value].y]
            right_shoulder = [landmarks[mp.solutions.pose.PoseLandmark.RIGHT_SHOULDER.value].x,
                              landmarks[mp.solutions.pose.PoseLandmark.RIGHT_SHOULDER.value].y]
            left_angle_val = calc_angle(left_hip, left_knee, left_heel)
            right_angle_val = calc_angle(right_hip, right_knee, right_heel)
            self.left_angles.append(int(left_angle_val))
            self.right_angles.append(int(right_angle_val))
            shoulder_dist = left_shoulder[0] - right_shoulder[0]
            knee_dist = left_knee[0] - right_knee[0]
            if shoulder_dist - knee_dist > 0.04:
                self.feedback = 'Open up your knees further apart to shoulder width!'
            else:
                self.feedback = ''
            if left_angle_val > 170 and right_angle_val > 170:
                self.state = "Up"
            if left_angle_val < 165 and right_angle_val < 165:
                self.feedback = 'Almost there... lower until height of hips!'
            if left_angle_val < 140 and right_angle_val < 140 and self.state == "Up":
                self.state = "Down"
                self.counter += 1
                self.feedback = 'Good rep!'
        except Exception as e:
            logging.error("Error in recognise_squat: " + str(e))
            self.left_angles.append(180)
            self.right_angles.append(180)

    def recognise_curl(self, detection):
        try:
            landmarks = detection.pose_landmarks.landmark
            left_wrist = [landmarks[mp.solutions.pose.PoseLandmark.LEFT_WRIST.value].x,
                          landmarks[mp.solutions.pose.PoseLandmark.LEFT_WRIST.value].y]
            left_shoulder = [landmarks[mp.solutions.pose.PoseLandmark.LEFT_SHOULDER.value].x,
                             landmarks[mp.solutions.pose.PoseLandmark.LEFT_SHOULDER.value].y]
            left_elbow = [landmarks[mp.solutions.pose.PoseLandmark.LEFT_ELBOW.value].x,
                          landmarks[mp.solutions.pose.PoseLandmark.LEFT_ELBOW.value].y]
            right_wrist = [landmarks[mp.solutions.pose.PoseLandmark.RIGHT_WRIST.value].x,
                           landmarks[mp.solutions.pose.PoseLandmark.RIGHT_WRIST.value].y]
            right_shoulder = [landmarks[mp.solutions.pose.PoseLandmark.RIGHT_SHOULDER.value].x,
                              landmarks[mp.solutions.pose.PoseLandmark.RIGHT_SHOULDER.value].y]
            right_elbow = [landmarks[mp.solutions.pose.PoseLandmark.RIGHT_ELBOW.value].x,
                           landmarks[mp.solutions.pose.PoseLandmark.RIGHT_ELBOW.value].y]
            left_elbow_angle = calc_angle(left_shoulder, left_elbow, left_wrist)
            right_elbow_angle = calc_angle(right_shoulder, right_elbow, right_wrist)
            self.left_angles.append(int(left_elbow_angle))
            self.right_angles.append(int(right_elbow_angle))
            if left_elbow_angle <= 30 and right_elbow_angle <= 30 and self.state == 'Down':
                self.state = "Up"
                self.counter += 1
                if left_elbow_angle <= 20 and right_elbow_angle <= 20:
                    self.feedback = "Don't go beyond your natural range of motion!"
                    self.range_flag = False
                else:
                    self.feedback = 'Well done!'
            if left_elbow_angle > 160 and right_elbow_angle > 160 and self.state == 'Up':
                self.state = "Down"
            if self.state == 'Down' and self.range_flag:
                self.feedback = 'Good! Complete another curl rep.'
            if not self.range_flag and self.state == 'Down':
                self.feedback = 'Adjust motion to natural arm range.'
        except Exception as e:
            logging.error("Error in recognise_curl: " + str(e))
            self.left_angles.append(180)
            self.right_angles.append(180)

    def recognise_situp(self, detection):
        try:
            landmarks = detection.pose_landmarks.landmark

            # Get relevant landmarks
            left_hip = [
                landmarks[mp.solutions.pose.PoseLandmark.LEFT_HIP.value].x,
                landmarks[mp.solutions.pose.PoseLandmark.LEFT_HIP.value].y,
            ]
            left_knee = [
                landmarks[mp.solutions.pose.PoseLandmark.LEFT_KNEE.value].x,
                landmarks[mp.solutions.pose.PoseLandmark.LEFT_KNEE.value].y,
            ]
            left_heel = [
                landmarks[mp.solutions.pose.PoseLandmark.LEFT_HEEL.value].x,
                landmarks[mp.solutions.pose.PoseLandmark.LEFT_HEEL.value].y,
            ]
            left_shoulder = [
                landmarks[mp.solutions.pose.PoseLandmark.LEFT_SHOULDER.value].x,
                landmarks[mp.solutions.pose.PoseLandmark.LEFT_SHOULDER.value].y,
            ]

            # Calculate angles:
            # 1) "Body" angle: Shoulder-Hip-Knee
            angle_body = calc_angle(left_shoulder, left_hip, left_knee)
            # 2) "Knee" angle: Hip-Knee-Heel
            angle_knee = calc_angle(left_hip, left_knee, left_heel)

            # Log the body angle (for plotting or further analysis)
            self.body_angles.append(int(angle_body))

            # ----------------------
            # Main logic:
            # ----------------------
            # 1) Detect "halfway" motion:
            #    If angle_body is between ~50° and 80° while going up, mark halfway.
            if 50 < angle_body < 80 and self.state == "Down":
                self.halfway = True

            # 2) If angle_body < 40 => "Up" position
            if angle_body < 40 and self.state == "Down":
                self.state = "Up"
                self.range_flag = True  # We’re in the up position now

            # 3) Once angle_body > 90 and angle_knee < 60 => "Down" position
            #    This indicates the user has come back down to resting:
            if angle_body > 90 and angle_knee < 60:
                self.state = "Down"

                # Check if the user at least got "halfway" (thus tried a rep)
                if self.halfway:
                    # If "range_flag" was still True, it means the user did
                    # a complete motion from Down -> Up -> Down
                    if self.range_flag:
                        self.counter += 1
                        self.feedback = "Good repetition!"
                    else:
                        self.feedback = "Did not perform a full sit-up."

                    # Reset for the next rep attempt
                    self.range_flag = False
                    self.halfway = False

            # 4) Check if the legs are not tucked in => angle_knee too large
            if angle_knee > 70:
                self.feedback = "Keep legs tucked in closer!"

        except Exception as e:
            # If something goes wrong, just log it and append a default angle
            self.body_angles.append(180)
            logging.error("Error in recognise_situp: " + str(e))

    def recognise_shoulder_press(self, detection):
        try:
            landmarks = detection.pose_landmarks.landmark
            left_wrist = [landmarks[mp.solutions.pose.PoseLandmark.LEFT_WRIST.value].x,
                          landmarks[mp.solutions.pose.PoseLandmark.LEFT_WRIST.value].y]
            left_elbow = [landmarks[mp.solutions.pose.PoseLandmark.LEFT_ELBOW.value].x,
                          landmarks[mp.solutions.pose.PoseLandmark.LEFT_ELBOW.value].y]
            left_shoulder = [landmarks[mp.solutions.pose.PoseLandmark.LEFT_SHOULDER.value].x,
                             landmarks[mp.solutions.pose.PoseLandmark.LEFT_SHOULDER.value].y]
            right_wrist = [landmarks[mp.solutions.pose.PoseLandmark.RIGHT_WRIST.value].x,
                           landmarks[mp.solutions.pose.PoseLandmark.RIGHT_WRIST.value].y]
            right_elbow = [landmarks[mp.solutions.pose.PoseLandmark.RIGHT_ELBOW.value].x,
                           landmarks[mp.solutions.pose.PoseLandmark.RIGHT_ELBOW.value].y]
            right_shoulder = [landmarks[mp.solutions.pose.PoseLandmark.RIGHT_SHOULDER.value].x,
                              landmarks[mp.solutions.pose.PoseLandmark.RIGHT_SHOULDER.value].y]
            left_elbow_angle = calc_angle(left_shoulder, left_elbow, left_wrist)
            right_elbow_angle = calc_angle(right_shoulder, right_elbow, right_wrist)
            self.left_angles.append(int(left_elbow_angle))
            self.right_angles.append(int(right_elbow_angle))
            if left_elbow_angle < 100 and right_elbow_angle < 100:
                self.state = "Down"
            if left_elbow_angle > 160 and right_elbow_angle > 160 and self.state == "Down":
                self.state = "Up"
                self.counter += 1
                self.feedback = "Good rep!"
        except Exception as e:
            logging.error("Error in recognise_shoulder_press: " + str(e))
            self.left_angles.append(180)
            self.right_angles.append(180)

# ----------------- Main Application -----------------
class ExerciseTrackerApp:
    TRAINER_PASSWORD = "trainerpass"

    def __init__(self):
        DatabaseManager.init_db()
        DatabaseManager.alter_sessions_table()
        self.current_user = None
        self.trainer_mode = False
        self.last_reps = 0
        self.session = None

        # Create the main window with a larger geometry for better readability.
        self.window = ttk.Window(themename="flatly")
        self.window.title("Exercise Tracker")
        if os.path.exists("icon.png"):
            try:
                icon_img = ImageTk.PhotoImage(file="icon.png")
                self.window.iconphoto(True, icon_img)
            except Exception as e:
                logging.error("Error setting icon: " + str(e))
        self.window.geometry("1200x900")

        # Set up global styles for a more professional look.
        self.style = ttk.Style()
        self.style.configure("TButton", font=BUTTON_FONT, padding=(10, 10), borderwidth=0, relief="flat")
        self.style.configure("TLabel", font=LABEL_FONT, padding=(5, 5), foreground="#333333")
        self.style.configure("TEntry", font=LABEL_FONT, padding=(5, 5))

        self.create_frames()
        self.hide_all_frames()
        self.show_user_mgmt()

    def create_frames(self):
        # ----- User Management Frame -----
        self.user_mgmt_frame = ttk.Frame(self.window, padding=20)
        lbl_um = ttk.Label(self.user_mgmt_frame, text="User Management")
        lbl_um.pack(pady=10)
        lbl_um.configure(font=TITLE_FONT)
        ttk.Button(self.user_mgmt_frame, text="Register", bootstyle=(PRIMARY, "pill"), command=self.show_register).pack(pady=5)
        ttk.Button(self.user_mgmt_frame, text="Login", bootstyle=(SUCCESS, "pill"), command=self.show_login).pack(pady=5)
        ttk.Button(self.user_mgmt_frame, text="Delete User", bootstyle=(DANGER, "pill"), command=self.show_delete).pack(pady=5)
        ttk.Button(self.user_mgmt_frame, text="Trainer Login", bootstyle=(INFO, "pill"), command=self.show_trainer_login).pack(pady=5)

        # ----- Register Frame -----
        self.register_frame = ttk.Frame(self.window, padding=20)
        lbl_reg = ttk.Label(self.register_frame, text="Register")
        lbl_reg.pack(pady=10)
        lbl_reg.configure(font=TITLE_FONT)
        ttk.Label(self.register_frame, text="Enter Username:").pack(pady=5)
        self.register_username_entry = ttk.Entry(self.register_frame, width=30)
        self.register_username_entry.pack(pady=5)
        ttk.Button(self.register_frame, text="Register", bootstyle=(PRIMARY, "pill"), command=self.register_user).pack(pady=5)
        ttk.Button(self.register_frame, text="Back", bootstyle=(SECONDARY, "pill"), command=self.back_to_user_mgmt_from_register).pack(pady=5)

        # ----- Login Frame -----
        self.login_frame = ttk.Frame(self.window, padding=20)
        lbl_login = ttk.Label(self.login_frame, text="Login")
        lbl_login.pack(pady=10)
        lbl_login.configure(font=TITLE_FONT)
        ttk.Label(self.login_frame, text="Enter Username:").pack(pady=5)
        self.login_username_entry = ttk.Entry(self.login_frame, width=30)
        self.login_username_entry.pack(pady=5)
        ttk.Button(self.login_frame, text="Login", bootstyle=(SUCCESS, "pill"), command=self.login_user).pack(pady=5)
        ttk.Button(self.login_frame, text="Back", bootstyle=(SECONDARY, "pill"), command=self.back_to_user_mgmt_from_login).pack(pady=5)

        # ----- Delete User Frame -----
        self.delete_frame = ttk.Frame(self.window, padding=20)
        lbl_del = ttk.Label(self.delete_frame, text="Delete User")
        lbl_del.pack(pady=10)
        lbl_del.configure(font=TITLE_FONT)
        ttk.Label(self.delete_frame, text="Enter Username to Delete:").pack(pady=5)
        self.delete_username_entry = ttk.Entry(self.delete_frame, width=30)
        self.delete_username_entry.pack(pady=5)
        ttk.Button(self.delete_frame, text="Delete", bootstyle=(DANGER, "pill"), command=self.delete_user).pack(pady=5)
        ttk.Button(self.delete_frame, text="Back", bootstyle=(SECONDARY, "pill"), command=self.back_to_user_mgmt_from_delete).pack(pady=5)

        # ----- Trainer Login Frame -----
        self.trainer_login_frame = ttk.Frame(self.window, padding=20)
        lbl_tr_login = ttk.Label(self.trainer_login_frame, text="Trainer Login")
        lbl_tr_login.pack(pady=10)
        lbl_tr_login.configure(font=TITLE_FONT)
        ttk.Label(self.trainer_login_frame, text="Enter Trainer Password:").pack(pady=5)
        self.trainer_password_entry = ttk.Entry(self.trainer_login_frame, width=30, show="*")
        self.trainer_password_entry.pack(pady=5)
        ttk.Button(self.trainer_login_frame, text="Login", bootstyle=(INFO, "pill"), command=self.trainer_login).pack(pady=5)
        ttk.Button(self.trainer_login_frame, text="Back", bootstyle=(SECONDARY, "pill"), command=self.back_to_user_mgmt_from_trainer).pack(pady=5)

        # ----- Trainer Menu Frame -----
        self.trainer_menu_frame = ttk.Frame(self.window, padding=20)
        lbl_tr_menu = ttk.Label(self.trainer_menu_frame, text="Trainer Menu")
        lbl_tr_menu.pack(pady=10)
        lbl_tr_menu.configure(font=TITLE_FONT)
        ttk.Label(self.trainer_menu_frame, text="Select User:").pack(pady=5)
        self.trainer_user_combo = ttk.Combobox(self.trainer_menu_frame, values=[])
        self.trainer_user_combo.pack(pady=5)
        ttk.Button(self.trainer_menu_frame, text="Download Report for Selected User", bootstyle=(INFO, "pill"), command=self.download_report_for_selected_user).pack(pady=5)
        ttk.Button(self.trainer_menu_frame, text="Back", bootstyle=(SECONDARY, "pill"), command=self.back_to_user_mgmt_from_trainer).pack(pady=5)

        # ----- Main Menu Frame -----
        self.menu_frame = ttk.Frame(self.window, padding=20)
        self.exercise_icon = self.load_icon("exercise_icon.png")
        self.report_icon = self.load_icon("report_icon.png")
        self.logout_icon = self.load_icon("logout_icon.png")
        self.menu_label = ttk.Label(self.menu_frame, text="")
        self.menu_label.pack(pady=10)
        ttk.Button(self.menu_frame, text="Perform Exercise", width=25, bootstyle=(SUCCESS, "pill"),
                   command=self.perform_exercise_menu, image=self.exercise_icon, compound=LEFT).pack(pady=10)
        ttk.Button(self.menu_frame, text="Download Report", width=25, bootstyle=(INFO, "pill"),
                   command=self.show_report_options, image=self.report_icon, compound=LEFT).pack(pady=10)
        ttk.Button(self.menu_frame, text="Logout", width=25, bootstyle=(DANGER, "pill"),
                   command=self.logout, image=self.logout_icon, compound=LEFT).pack(pady=10)

        # ----- Exercise Selection Frame -----
        self.exercise_frame = ttk.Frame(self.window, padding=20)
        ttk.Label(self.exercise_frame, text="Choose Exercise:").pack(pady=10)
        self.exercise_combo = ttk.Combobox(self.exercise_frame,
                                           values=["Squat", "Arm Curl", "Sit-up", "Shoulder Press"])
        self.exercise_combo.set("Squat")
        self.exercise_combo.pack(pady=10)
        self.ref_frame = ttk.Frame(self.exercise_frame)
        self.ref_frame.pack(pady=10)
        self.ref_img_label = ttk.Label(self.ref_frame)
        self.ref_img_label.pack()
        self.exercise_combo.bind("<<ComboboxSelected>>", self.update_reference_image)
        self.update_reference_image()
        ttk.Label(self.exercise_frame, text="Enter Number of Reps:").pack(pady=10)
        self.reps_entry = ttk.Entry(self.exercise_frame, width=10)
        self.reps_entry.pack(pady=10)
        ttk.Button(self.exercise_frame, text="Start", bootstyle=(PRIMARY, "pill"), command=self.start_exercise).pack(pady=20)

        # ----- Detection Frame -----
        self.detection_frame = ttk.Frame(self.window, padding=20)
        self.video_label = ttk.Label(self.detection_frame)
        self.video_label.pack(pady=10)
        self.rep_label = ttk.Label(self.detection_frame, text="REPS: 0")
        self.rep_label.pack(pady=5)
        self.feedback_label = ttk.Label(self.detection_frame, text="FEEDBACK: ")
        self.feedback_label.pack(pady=5)
        ttk.Button(self.detection_frame, text="Stop Set", bootstyle=(WARNING, "pill"), command=self.stop_set).pack(pady=5)
        # Override rep and feedback label fonts to be extra large.
        self.rep_label.configure(font=REP_FONT)
        self.feedback_label.configure(font=FEEDBACK_FONT)

        # ----- Result Frame -----
        self.result_frame = ttk.Frame(self.window, padding=20)
        self.result_label = ttk.Label(self.result_frame, text="")
        self.result_label.pack(pady=10)
        # A separate label for the textual session summary:
        self.result_summary_label = ttk.Label(
            self.result_frame,
            text="",
            wraplength=600,  # Let lines wrap nicely
            justify=LEFT  # Left-align text
        )
        self.result_summary_label.pack(pady=5)

        # A label to hold the final graph image (above the summary text).
        self.result_graph_label = ttk.Label(self.result_frame)
        self.result_graph_label.pack(pady=10)

        # A scrolled text box for the session summary
        self.result_summary_text = ScrolledText(
            self.result_frame,
            wrap='word',  # wrap lines by word boundaries
            width=80,
            height=10  # enough lines to see some text
        )
        self.result_summary_text.pack(pady=10, padx=10, fill='both', expand=True)

        # By default, the user can type in a Text widget. We'll make it read-only later.

        ttk.Button(self.result_frame, text="Return to Home", bootstyle=(SUCCESS, "pill"), command=self.switch_to_menu_from_result).pack(pady=5)
        ttk.Button(self.result_frame, text="Download Report", bootstyle=(INFO, "pill"), command=self.show_report_options).pack(pady=5)
        ttk.Button(self.result_frame, text="Do Another Set", bootstyle=(PRIMARY, "pill"), command=self.new_set).pack(pady=5)
        # Override the result label font to be large.
        self.result_label.configure(font=TITLE_FONT)

    def load_icon(self, path, size=(24, 24)):
        if os.path.exists(path):
            img = Image.open(path)
            try:
                resample_filter = Image.Resampling.LANCZOS
            except AttributeError:
                resample_filter = Image.LANCZOS
            img = img.resize(size, resample=resample_filter)
            return ImageTk.PhotoImage(img)
        return None

    def hide_all_frames(self):
        for frame in [self.user_mgmt_frame, self.register_frame, self.login_frame, self.delete_frame,
                      self.trainer_login_frame, self.trainer_menu_frame, self.menu_frame, self.exercise_frame,
                      self.detection_frame, self.result_frame]:
            frame.pack_forget()

    # ------------- User Management Methods -------------
    def show_user_mgmt(self):
        self.hide_all_frames()
        self.user_mgmt_frame.pack(fill='both', expand=True)

    def show_register(self):
        self.hide_all_frames()
        self.register_frame.pack(fill='both', expand=True)

    def back_to_user_mgmt_from_register(self):
        self.register_frame.pack_forget()
        self.show_user_mgmt()

    def show_login(self):
        self.hide_all_frames()
        self.login_frame.pack(fill='both', expand=True)

    def back_to_user_mgmt_from_login(self):
        self.login_frame.pack_forget()
        self.show_user_mgmt()

    def show_delete(self):
        self.hide_all_frames()
        self.delete_frame.pack(fill='both', expand=True)

    def back_to_user_mgmt_from_delete(self):
        self.delete_frame.pack_forget()
        self.show_user_mgmt()

    def show_trainer_login(self):
        self.hide_all_frames()
        self.trainer_login_frame.pack(fill='both', expand=True)

    def back_to_user_mgmt_from_trainer(self):
        self.trainer_login_frame.pack_forget()
        self.trainer_menu_frame.pack_forget()
        self.show_user_mgmt()

    def register_user(self):
        username = self.register_username_entry.get().strip()
        if not username:
            messagebox.showerror("Error", "Please enter a username.")
            return
        conn = sqlite3.connect(DatabaseManager.DB_NAME)
        c = conn.cursor()
        c.execute("SELECT * FROM users WHERE username=?", (username,))
        if c.fetchone() is not None:
            messagebox.showerror("Error", "Username already registered.")
            conn.close()
            return
        c.execute("INSERT INTO users (username) VALUES (?)", (username,))
        conn.commit()
        conn.close()
        messagebox.showinfo("Success", f"User '{username}' registered successfully.")
        self.back_to_user_mgmt_from_register()

    def login_user(self):
        username = self.login_username_entry.get().strip()
        if not username:
            messagebox.showerror("Error", "Please enter a username.")
            return
        conn = sqlite3.connect(DatabaseManager.DB_NAME)
        c = conn.cursor()
        c.execute("SELECT * FROM users WHERE username=?", (username,))
        if c.fetchone() is None:
            messagebox.showerror("Error", "Username not registered. Please register first.")
            conn.close()
            return
        conn.close()
        self.current_user = username
        self.trainer_mode = False
        self.login_frame.pack_forget()
        self.show_menu()

    def delete_user(self):
        username = self.delete_username_entry.get().strip()
        if not username:
            messagebox.showerror("Error", "Please enter a username.")
            return
        conn = sqlite3.connect(DatabaseManager.DB_NAME)
        c = conn.cursor()
        c.execute("SELECT * FROM users WHERE username=?", (username,))
        if c.fetchone() is None:
            messagebox.showerror("Error", "Username not found.")
            conn.close()
            return
        if messagebox.askyesno("Confirm Delete", f"Are you sure you want to delete user '{username}'?"):
            c.execute("DELETE FROM users WHERE username=?", (username,))
            conn.commit()
            messagebox.showinfo("Deleted", f"User '{username}' deleted successfully.")
        conn.close()
        self.back_to_user_mgmt_from_delete()

    def trainer_login(self):
        password = self.trainer_password_entry.get().strip()
        if password != self.TRAINER_PASSWORD:
            messagebox.showerror("Error", "Incorrect trainer password.")
            return
        self.trainer_mode = True
        self.trainer_login_frame.pack_forget()
        self.update_trainer_user_list()
        self.trainer_menu_frame.pack(fill='both', expand=True)

    def update_trainer_user_list(self):
        conn = sqlite3.connect(DatabaseManager.DB_NAME)
        c = conn.cursor()
        c.execute("SELECT username FROM users")
        rows = c.fetchall()
        conn.close()
        user_list = [row[0] for row in rows]
        self.trainer_user_combo['values'] = user_list
        if user_list:
            self.trainer_user_combo.set(user_list[0])
        else:
            self.trainer_user_combo.set("")

    def download_report_for_selected_user(self):
        self.show_trainer_report_options()

    def show_trainer_report_options(self):
        selected_user = self.trainer_user_combo.get().strip()
        if not selected_user:
            messagebox.showerror("Error", "No user selected.")
            return
        options_window = ttk.Toplevel(self.window)
        options_window.title("Report Options for " + selected_user)
        options_window.geometry("400x300")
        ttk.Label(options_window, text="Select Time Range for Report:").pack(pady=10)
        time_options = ["Past Hour", "Past Day", "Past 3 Days", "Past Week", "Past Month", "Lifetime"]
        time_range_var = ttk.StringVar(value="Lifetime")
        time_range_combo = ttk.Combobox(options_window, textvariable=time_range_var, values=time_options, state="readonly")
        time_range_combo.pack(pady=5)
        include_var = ttk.BooleanVar(value=True)
        include_check = ttk.Checkbutton(options_window, text="Include Frames and Angles", variable=include_var)
        include_check.pack(pady=5)
        include_graph_var = ttk.BooleanVar(value=True)
        include_graph_check = ttk.Checkbutton(options_window, text="Include Graph", variable=include_graph_var)
        include_graph_check.pack(pady=5)

        def on_generate_report():
            selected_range = time_range_var.get()
            include_details = include_var.get()
            include_graph = include_graph_var.get()
            options_window.destroy()
            ReportGenerator.generate_pdf_report(self.current_user, selected_range, include_details, include_graph)

        ttk.Button(options_window, text="Generate Report", bootstyle=(PRIMARY, "pill"), command=on_generate_report).pack(pady=20)

    # ------------- Main Menu Methods -------------
    def show_menu(self):
        self.hide_all_frames()
        self.menu_label.config(text=f"Welcome, {self.current_user}!")
        self.menu_frame.pack(fill='both', expand=True)

    def perform_exercise_menu(self):
        self.menu_frame.pack_forget()
        self.exercise_frame.pack(fill='both', expand=True)

    def logout(self):
        self.current_user = None
        self.trainer_mode = False
        self.menu_frame.pack_forget()
        self.exercise_frame.pack_forget()
        self.detection_frame.pack_forget()
        self.result_frame.pack_forget()
        self.show_user_mgmt()

    def update_reference_image(self, event=None):
        ex = self.exercise_combo.get()
        ref_path = REFERENCE_IMAGES.get(ex)
        if ref_path and os.path.exists(ref_path):
            img = Image.open(ref_path)
            try:
                resample_filter = Image.Resampling.LANCZOS
            except AttributeError:
                resample_filter = Image.LANCZOS
            img = img.resize((300, 200), resample=resample_filter)
            photo = ImageTk.PhotoImage(img)
            self.ref_img_label.config(image=photo)
            self.ref_img_label.image = photo
        else:
            self.ref_img_label.config(text="No reference image available.", image="")

    # ------------- Exercise & Detection Methods -------------
    def start_exercise(self):
        exercise = self.exercise_combo.get()
        try:
            max_reps = int(self.reps_entry.get())
        except ValueError:
            messagebox.showerror("Invalid Input", "Please enter a valid number of reps.")
            return
        self.last_reps = max_reps
        self.session = ExerciseSession(exercise, max_reps)
        self.exercise_frame.pack_forget()
        self.detection_frame.pack(fill='both', expand=True)
        self.process_exercise()

    def process_exercise(self):
        # Increase the capture resolution so the camera window is bigger.
        cap = cv2.VideoCapture(0)
        WIDTH = 1280
        HEIGHT = 720
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, WIDTH)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, HEIGHT)

        mp_drawing = mp.solutions.drawing_utils
        mp_pose_local = mp.solutions.pose

        with mp_pose_local.Pose(min_detection_confidence=0.5, min_tracking_confidence=0.5) as pose:
            while cap.isOpened():
                ret, frame = cap.read()
                if not ret:
                    break
                if self.session.stop_exercise:
                    break

                # 1) Flip the frame horizontally (mirror it).
                frame = cv2.flip(frame, 1)

                # 2) ALWAYS increment frame_count and append to frames (like the reference code).
                self.session.frame_count += 1
                self.session.frames.append(self.session.frame_count)

                # 3) Process the frame with Mediapipe.
                image = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                image.flags.writeable = False
                detection = pose.process(image)

                # 4) Convert back to BGR and draw landmarks regardless of whether detection found anything.
                image = cv2.cvtColor(image, cv2.COLOR_RGB2BGR)
                image.flags.writeable = True
                mp_drawing.draw_landmarks(
                    image,
                    detection.pose_landmarks,
                    mp_pose_local.POSE_CONNECTIONS,
                    mp_drawing.DrawingSpec(color=(245, 117, 66), thickness=2, circle_radius=2),
                    mp_drawing.DrawingSpec(color=(245, 66, 230), thickness=2, circle_radius=2)
                )

                # 5) Call your exercise logic unconditionally so angles get appended or defaulted to 180 on error.
                self.session.process_frame(detection)

                # 6) Convert frame to a PhotoImage and show it in the GUI.
                img = Image.fromarray(image)
                imgtk = ImageTk.PhotoImage(img)
                self.video_label.config(image=imgtk)
                self.video_label.image = imgtk

                # Update rep count and feedback in the GUI
                self.rep_label.config(text=f"REPS: {self.session.counter}")
                self.feedback_label.config(text=f"FEEDBACK: {self.session.feedback}")
                self.detection_frame.update_idletasks()
                self.detection_frame.update()

                # 7) Stop if the user has done enough reps or presses 'q'
                if self.session.counter >= self.session.max_reps or cv2.waitKey(10) & 0xFF == ord('q'):
                    break

        cap.release()
        cv2.destroyAllWindows()
        self.show_results()

    def stop_set(self):
        if self.session:
            self.session.stop_exercise = True

    def show_results(self):
        graph_file = ReportGenerator.plot_viz(
            self.session.exercise,
            self.session.frames,
            self.session.left_angles,
            self.session.right_angles,
            self.session.body_angles
        )
        # Identify min/max angles
        lowest_angle_val = None
        highest_angle_val = None
        if self.session.exercise in ["Squat", "Arm Curl", "Shoulder Press"]:
            if self.session.left_angles and self.session.right_angles:
                lowest_angle_val = min(min(self.session.left_angles), min(self.session.right_angles))
                highest_angle_val = max(max(self.session.left_angles), max(self.session.right_angles))
        elif self.session.exercise == "Sit-up":
            if self.session.body_angles:
                lowest_angle_val = min(self.session.body_angles)
                highest_angle_val = max(self.session.body_angles)

        # Simple "performance rating"
        performance_rating = 0
        if self.session.counter > 0:
            performance_rating = round((self.session.counter / self.session.counter) * 10, 1)

        # Build the textual summary
        session_summary = (
            f"Reps Completed: {self.session.counter}\n"
            f"Lowest Angle: {lowest_angle_val}\n"
            f"Highest Angle: {highest_angle_val}\n"
            f"Performance: {performance_rating} / 10\n\n"
            f"Frames: {self.session.frames}\n"
            f"Left Angles: {self.session.left_angles}\n"
            f"Right Angles: {self.session.right_angles}\n"
            f"Body Angles: {self.session.body_angles}\n"
        )

        # Save data
        DatabaseManager.save_session_data(
            self.current_user,
            self.session.exercise,
            self.session.counter,
            session_summary,
            graph_file
        )

        # Update the "Congratulations" label
        self.result_label.config(
            text=f"Congratulations! You completed {self.session.counter} {self.session.exercise.lower()}s!"
        )

        # Show the graph
        if graph_file and os.path.exists(graph_file):
            try:
                plot_img = Image.open(graph_file)
                imgtk = ImageTk.PhotoImage(plot_img)
                self.result_graph_label.config(image=imgtk, text="")
                self.result_graph_label.image = imgtk
            except Exception as e:
                logging.error("Error showing graph image: " + str(e))
                self.result_graph_label.config(text="(Error showing graph.)", image="")
        else:
            self.result_graph_label.config(text="No graph available.", image="")

        # Show the summary in the scrolled text
        self.result_summary_text.config(state='normal')
        self.result_summary_text.delete("1.0", "end")
        self.result_summary_text.insert("end", session_summary)
        self.result_summary_text.config(state='disabled')

        # Switch frames
        self.detection_frame.pack_forget()
        self.result_frame.pack(fill='both', expand=True)

    def new_set(self):
        self.result_frame.pack_forget()
        self.reps_entry.delete(0, 'end')
        self.reps_entry.insert(0, str(self.last_reps))
        self.exercise_combo.set(self.session.exercise if self.session else "Squat")
        self.exercise_frame.pack(fill='both', expand=True)

    def show_report_options(self):
        options_window = ttk.Toplevel(self.window)
        options_window.title("Report Options")
        options_window.geometry("400x300")
        ttk.Label(options_window, text="Select Time Range for Report:").pack(pady=10)
        time_options = ["Past Hour", "Past Day", "Past 3 Days", "Past Week", "Past Month", "Lifetime"]
        time_range_var = ttk.StringVar(value="Lifetime")
        time_range_combo = ttk.Combobox(options_window, textvariable=time_range_var, values=time_options, state="readonly")
        time_range_combo.pack(pady=5)
        include_var = ttk.BooleanVar(value=True)
        include_check = ttk.Checkbutton(options_window, text="Include Frames and Angles", variable=include_var)
        include_check.pack(pady=5)
        include_graph_var = ttk.BooleanVar(value=True)
        include_graph_check = ttk.Checkbutton(options_window, text="Include Graph", variable=include_graph_var)
        include_graph_check.pack(pady=5)

        def on_generate_report():
            selected_range = time_range_var.get()
            include_details = include_var.get()
            include_graph = include_graph_var.get()
            options_window.destroy()
            ReportGenerator.generate_pdf_report(self.current_user, selected_range, include_details, include_graph)

        ttk.Button(options_window, text="Generate Report", bootstyle=(PRIMARY, "pill"), command=on_generate_report).pack(pady=20)

    def switch_to_menu_from_result(self):
        self.result_frame.pack_forget()
        self.show_menu()

    def run(self):
        self.window.mainloop()

# ----------------- Main Entry Point -----------------
if __name__ == "__main__":
    app = ExerciseTrackerApp()
    app.run()
