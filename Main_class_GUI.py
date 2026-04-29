import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext
from pathlib import Path
import threading
import shutil
import pydicom

from Patient import Patient
from Recon import Recon
from E7_Engine import E7engine

class E7PipelineApp:
    def __init__(self, root):
        self.root = root
        self.root.title("E7 Pipeline Automatic Reconstruction")
        self.root.geometry("850x750")
        
        self.main_path = tk.StringVar()
        self.recon_type = tk.StringVar(value="Dynamic")
        self.num_static = tk.IntVar(value=1) # Contatore per le recon statiche
        
        self.param_files_paths = {
            "Static": None,
            "Dynamic 30m": None,
            "Dynamic 20m": None,
            "Dynamic 10m": None,
            "Dynamic 5m": None
        }
        
        self.setup_ui()
        self.update_param_choices() 

    def setup_ui(self):
        ### Main Folder
        frame_path = ttk.LabelFrame(self.root, text="1. Select Patient Folder", padding=10)
        frame_path.pack(fill="x", padx=10, pady=5)
        
        ttk.Entry(frame_path, textvariable=self.main_path, state="readonly", width=70).pack(side="left", padx=5)
        ttk.Button(frame_path, text="Browse Folder...", command=self.browse_main_folder).pack(side="left")

        ### Preprocessing
        frame_prep = ttk.LabelFrame(self.root, text="2. Preprocessing (Data Organization)", padding=10)
        frame_prep.pack(fill="x", padx=10, pady=5)
        
        ttk.Label(frame_prep, text="Organize raw data into MP-ID structure before running the pipeline:").pack(side="left", padx=5)
        ttk.Button(frame_prep, text="Organize Raw Data...", command=self.open_preprocessing_window).pack(side="right", padx=5)

        ### Reconstruction Type
        frame_recon = ttk.LabelFrame(self.root, text="3. Select the Reconstruction", padding=10)
        frame_recon.pack(fill="x", padx=10, pady=5)
        
        ttk.Radiobutton(frame_recon, text="Dynamic", variable=self.recon_type, value="Dynamic", command=self.update_param_choices).pack(side="left", padx=10)
        ttk.Radiobutton(frame_recon, text="Static", variable=self.recon_type, value="Static", command=self.update_param_choices).pack(side="left", padx=10)

        # Spinbox per decidere quante recon statiche fare
        self.lbl_num_static = ttk.Label(frame_recon, text="N. Recons:")
        self.spin_num_static = ttk.Spinbox(frame_recon, from_=1, to=10, textvariable=self.num_static, width=5, command=self.update_param_choices, state="readonly")

        ### Parameter Files
        frame_editor = ttk.LabelFrame(self.root, text="4. Select and Modify Params File", padding=10)
        frame_editor.pack(fill="both", expand=True, padx=10, pady=5)
        
        top_editor = ttk.Frame(frame_editor)
        top_editor.pack(fill="x", pady=5)
        
        ttk.Label(top_editor, text="Slot:").pack(side="left")
        self.combo_slots = ttk.Combobox(top_editor, state="readonly", width=15)
        self.combo_slots.pack(side="left", padx=5)
        self.combo_slots.bind("<<ComboboxSelected>>", self.on_slot_selected)
        
        ttk.Button(top_editor, text="Load Single...", command=self.assign_file_to_slot).pack(side="left", padx=5)
        ttk.Button(top_editor, text="Auto-Load ALL...", command=self.assign_all_files).pack(side="left", padx=5)
        
        self.lbl_current_file = ttk.Label(top_editor, text="No File Selected", foreground="blue")
        self.lbl_current_file.pack(side="left", padx=10)
        
        ttk.Button(top_editor, text="Save Changes", command=self.save_file_content).pack(side="right")
        
        self.text_editor = scrolledtext.ScrolledText(frame_editor, height=12, width=80)
        self.text_editor.pack(fill="both", expand=True, pady=5)

        
        frame_run = ttk.Frame(self.root, padding=10)
        frame_run.pack(fill="x", padx=10, pady=5)
        
        self.btn_run = ttk.Button(frame_run, text="Run Reconstruction", command=self.start_pipeline_thread)
        self.btn_run.pack(fill="x")

    ### Preprocessing step
    def open_preprocessing_window(self):
        if pydicom is None:
            messagebox.showerror("Missing Library", "The 'pydicom' library is required to read DICOM/IMA headers.\nPlease run: pip install pydicom")
            return

        if not self.main_path.get():
            messagebox.showwarning("Warning", "Please select a main folder first.")
            return

        main_dir = Path(self.main_path.get())
        
        raw_folders = [
                            f for f in main_dir.iterdir() 
                            if f.is_dir() and (
                                (f.name.lower().startswith("mp-") and "_" in f.name) or not f.name.lower().startswith("mp-")
                            )
                        ]
        
        if not raw_folders:
            messagebox.showinfo("Info", "No raw folders found. All folders are already organized as MP-.")
            return

        prep_win = tk.Toplevel(self.root)
        prep_win.title("Preprocessing: Raw Data Organizer")
        prep_win.geometry("900x680")
        
        selected_raw_folder = tk.StringVar()
        ptd_files_list = []
        ct_series_data = [] 

        ### Folder containg RAW data from QUADRA: .ptd files and .ima files
        ttk.Label(prep_win, text="1. Select Raw Folder:", font=("Arial", 10, "bold")).pack(anchor="w", padx=10, pady=(10,0))
        combo_raw = ttk.Combobox(prep_win, textvariable=selected_raw_folder, state="readonly", width=80)
        combo_raw['values'] = [f.name for f in raw_folders]
        combo_raw.pack(padx=10, pady=5, anchor="w")

        ttk.Label(prep_win, text="2. Patient ID (Must be a number):", font=("Arial", 10, "bold")).pack(anchor="w", padx=10, pady=(10,0))
        entry_id = ttk.Entry(prep_win, width=20)
        entry_id.pack(anchor="w", padx=10, pady=5)

        ### Selection of listmode files
        ttk.Label(prep_win, text="3. Select EXACTLY 4 .ptd files:", font=("Arial", 10, "bold")).pack(anchor="w", padx=10, pady=(10,0))
        listbox_ptd = tk.Listbox(prep_win, selectmode=tk.MULTIPLE, width=120, height=8)
        listbox_ptd.pack(padx=10, pady=5)

        ### Selection of CT slices
        ttk.Label(prep_win, text="4. Select the CT Series:", font=("Arial", 10, "bold")).pack(anchor="w", padx=10, pady=(10,0))
        combo_ct = ttk.Combobox(prep_win, state="readonly", width=120)
        combo_ct.pack(padx=10, pady=5)

        progress_var = tk.DoubleVar()
        progress_bar = ttk.Progressbar(prep_win, orient="horizontal", mode="determinate", variable=progress_var)
        lbl_status = ttk.Label(prep_win, text="")

        def on_raw_folder_change(event):
            folder_path = main_dir / selected_raw_folder.get()
            
            lbl_status.config(text="Scanning metadata... please wait (this may take a few seconds).")
            lbl_status.pack(anchor="w", padx=10, pady=5)
            prep_win.update()
            
            ptd_files_set = set(folder_path.rglob("*.ptd"))
            ptd_files_list.clear()
            ptd_files_list.extend(list(ptd_files_set))
            
            listbox_ptd.delete(0, tk.END)
            for p in ptd_files_list:
                listbox_ptd.insert(tk.END, str(p.relative_to(folder_path)))

            all_dicoms = [f for f in folder_path.rglob("*") if f.is_file() and f.suffix.lower() in ['.dcm', '.ima']]
            series_dict = {} 
            
            for f in all_dicoms:
                try:
                    ds = pydicom.dcmread(str(f), stop_before_pixels=True)
                    uid = ds.SeriesInstanceUID
                    
                    if uid not in series_dict:
                        series_dict[uid] = {
                            'files': [],
                            'modality': str(getattr(ds, 'Modality', 'UNKNOWN')),
                            'desc': str(getattr(ds, 'SeriesDescription', 'No_Description')),
                            'series_num': str(getattr(ds, 'SeriesNumber', 'N/A'))
                        }
                    series_dict[uid]['files'].append(f)
                except Exception:
                    continue

            valid_series = []
            for uid, data in series_dict.items():
                mod = data['modality'].upper()
                desc_lower = data['desc'].lower()
                
                if mod == 'CT' and '50 cm' not in desc_lower and '50cm' not in desc_lower:
                    valid_series.append(data)
            
            valid_series.sort(key=lambda x: len(x['files']), reverse=True)
            
            ct_series_data.clear()
            ct_series_data.extend(valid_series)

            combo_ct['values'] = [f"Series {s['series_num']} | {s['desc']} | Slices: {len(s['files'])}" for s in ct_series_data]
            if combo_ct['values']:
                combo_ct.current(0) 
                lbl_status.config(text="Scan complete. Ready to create structure.")
            else:
                combo_ct.set('')
                lbl_status.config(text="No valid CT series found (without '50 cm').")

        combo_raw.bind("<<ComboboxSelected>>", on_raw_folder_change)

        def process_files_thread(raw_name, pat_id, selected_ptd_indices, ct_selection_idx):
            raw_path = main_dir / raw_name
            target_mp_folder = main_dir / f"MP-{pat_id}"
            target_sub_folder = target_mp_folder / f"Sub-{pat_id}"
            target_ct_folder = target_sub_folder / "CT" 

            try:
                target_ct_folder.mkdir(parents=True, exist_ok=True)

                ct_files_to_copy = ct_series_data[ct_selection_idx]['files']
                
                total_tasks = len(selected_ptd_indices) + len(ct_files_to_copy) + 1
                prep_win.after(0, lambda: progress_bar.config(maximum=total_tasks))
                completed_tasks = 0

                ### Copy .ptd files
                for idx in selected_ptd_indices:
                    src_ptd = ptd_files_list[idx]
                    shutil.copy2(src_ptd, target_sub_folder / src_ptd.name)
                    completed_tasks += 1
                    prep_win.after(0, lambda c=completed_tasks: progress_var.set(c))
                    prep_win.after(0, lambda c=completed_tasks: lbl_status.config(text=f"Copying .ptd files... ({c}/{total_tasks-1})"))
                
                #### Copy CT slices
                for file in ct_files_to_copy:
                    shutil.copy2(file, target_ct_folder / file.name)
                    completed_tasks += 1
                    prep_win.after(0, lambda c=completed_tasks: progress_var.set(c))
                    prep_win.after(0, lambda c=completed_tasks: lbl_status.config(text=f"Copying CT series... ({c}/{total_tasks-1})"))

                prep_win.after(0, lambda: lbl_status.config(text="Moving original raw folder..."))
                shutil.move(str(raw_path), str(target_mp_folder / raw_path.name))
                
                completed_tasks += 1
                prep_win.after(0, lambda c=completed_tasks: progress_var.set(c))

                def on_finish():
                    messagebox.showinfo("Success", f"Data organized successfully!\nRaw folder moved inside {target_mp_folder.name}", parent=prep_win)
                    prep_win.destroy()
                
                prep_win.after(0, on_finish)
                
            except Exception as e:
                prep_win.after(0, lambda err=e: messagebox.showerror("Error", f"Error during data organization:\n{err}", parent=prep_win))
                prep_win.after(0, lambda: btn_process.config(state="normal"))

        def process_folder():
            raw_name = selected_raw_folder.get()
            pat_id = entry_id.get().strip()
            selected_ptd_indices = listbox_ptd.curselection()
            ct_selection_idx = combo_ct.current()

            if not raw_name:
                messagebox.showwarning("Warning", "Select a raw folder.", parent=prep_win)
                return
            if not pat_id:
                messagebox.showwarning("Warning", "Insert Patient ID.", parent=prep_win)
                return
            if len(selected_ptd_indices) != 4:
                messagebox.showwarning("Warning", f"You must select exactly 4 .ptd files. You selected {len(selected_ptd_indices)}.", parent=prep_win)
                return
            if ct_selection_idx == -1:
                messagebox.showwarning("Warning", "Select a CT series.", parent=prep_win)
                return

            progress_bar.pack(fill="x", padx=10, pady=(15, 5))
            btn_process.config(state="disabled")

            threading.Thread(
                target=process_files_thread, 
                args=(raw_name, pat_id, selected_ptd_indices, ct_selection_idx), 
                daemon=True
            ).start()

        btn_process = ttk.Button(prep_win, text="Create MP Structure", command=process_folder)
        btn_process.pack(pady=15)


    def update_param_choices(self):
        if self.recon_type.get() == "Static":
            self.lbl_num_static.pack(side="left", padx=(30, 5))
            self.spin_num_static.pack(side="left")
            
            num = self.num_static.get()
            slots = [f"Static {i+1}" for i in range(num)]
            self.combo_slots['values'] = slots
            
            for s in slots:
                if s not in self.param_files_paths:
                    self.param_files_paths[s] = None
        else:
            self.lbl_num_static.pack_forget()
            self.spin_num_static.pack_forget()
            
            self.combo_slots['values'] = ["Static", "Dynamic 30m", "Dynamic 20m", "Dynamic 10m", "Dynamic 5m"]
            if "Static" not in self.param_files_paths:
                self.param_files_paths["Static"] = None
                
        self.combo_slots.current(0)
        self.on_slot_selected()


    def browse_main_folder(self):
        folder = filedialog.askdirectory(title="Select Folder")
        if folder:
            self.main_path.set(folder)

    def assign_file_to_slot(self):
        """Loads a single file for the currently selected slot."""
        slot = self.combo_slots.get()
        filepath = filedialog.askopenfilename(
            title=f"Select file for {slot}",
            filetypes=[("Text Files", "*.txt"), ("All Files", "*.*")]
        )
        if filepath:
            self.param_files_paths[slot] = Path(filepath)
            self.on_slot_selected()

    def assign_all_files(self):
        """Allows the user to select multiple files at once and auto-assigns them based on their names."""
        filepaths = filedialog.askopenfilenames(
            title="Select all parameter files (Static and Dynamic)",
            filetypes=[("Text Files", "*.txt"), ("All Files", "*.*")]
        )
        
        if not filepaths: 
            return
            
        assigned_slots = []
        static_counter = 1
        num_statics = self.num_static.get() if self.recon_type.get() == "Static" else 1

        for path_str in filepaths:
            p = Path(path_str)
            name = p.name.lower()
            
            if "static" in name or "lym" in name:
                if self.recon_type.get() == "Static":
                    if static_counter <= num_statics:
                        slot_name = f"Static {static_counter}"
                        self.param_files_paths[slot_name] = p
                        assigned_slots.append(slot_name)
                        static_counter += 1
                else:
                    if "Static" not in assigned_slots:
                        self.param_files_paths["Static"] = p
                        assigned_slots.append("Static")
            elif "30" in name:
                self.param_files_paths["Dynamic 30m"] = p
                assigned_slots.append("Dynamic 30m")
            elif "20" in name:
                self.param_files_paths["Dynamic 20m"] = p
                assigned_slots.append("Dynamic 20m")
            elif "10" in name:
                self.param_files_paths["Dynamic 10m"] = p
                assigned_slots.append("Dynamic 10m")
            elif "5" in name:
                self.param_files_paths["Dynamic 5m"] = p
                assigned_slots.append("Dynamic 5m")
                
        self.on_slot_selected()
        
        if assigned_slots:
            messagebox.showinfo("Auto-Load Complete", f"Successfully assigned {len(assigned_slots)} files based on names:\n\n" + "\n".join(assigned_slots))
        else:
            messagebox.showwarning("Auto-Load Warning", "Could not match any filenames to the required slots. Please ensure files contain keywords like 'static', '30','20', '10', or '5'.")

    def on_slot_selected(self, event=None):
        slot = self.combo_slots.get()
        filepath = self.param_files_paths.get(slot)
        self.text_editor.delete(1.0, tk.END)
        
        if filepath and filepath.exists():
            self.lbl_current_file.config(text=filepath.name)
            try:
                with open(filepath, "r") as f:
                    self.text_editor.insert(tk.END, f.read())
            except Exception as e:
                messagebox.showerror("Error", f"Error reading file:\n{e}")
        else:
            self.lbl_current_file.config(text="No file selected")

    def save_file_content(self):
        slot = self.combo_slots.get()
        filepath = self.param_files_paths.get(slot)
        
        if not filepath:
            messagebox.showwarning("Error", "Load a file before changing it.")
            return
            
        content = self.text_editor.get(1.0, tk.END).strip()
        try:
            with open(filepath, "w") as f:
                f.write(content)
            messagebox.showinfo("Success", f"Changes successfully saved for:\n{filepath.name}")
        except Exception as e:
            messagebox.showerror("Error", f"Error saving file:\n{e}")

    def start_pipeline_thread(self):
        if not self.main_path.get():
            messagebox.showwarning("Warning", "Select patient folder.")
            return
            
        if self.recon_type.get() == "Dynamic":
            missing_static = not self.param_files_paths.get("Static")
            dyn_slots = ["Dynamic 30m", "Dynamic 20m", "Dynamic 10m", "Dynamic 5m"]
            has_any_dyn = any(self.param_files_paths.get(s) is not None for s in dyn_slots)
            
            if missing_static or not has_any_dyn:
                messagebox.showwarning("Missing files", "You must select a param file for 'Static' and at least one 'Dynamic' slot.")
                return
        else:
            num = self.num_static.get()
            for i in range(num):
                if not self.param_files_paths.get(f"Static {i+1}"):
                    messagebox.showwarning("Missing files", f"You must select a param file for 'Static {i+1}'.")
                    return

        self.btn_run.config(state="disabled", text="Executing...")
        threading.Thread(target=self.run_pipeline, daemon=True).start()

    def run_pipeline(self):
        try:
            main_path = Path(self.main_path.get())
            dyn_flag = (self.recon_type.get() == "Dynamic")
            path_js = "C:/JSRecon12/JSRecon12.js"
            
            if dyn_flag:
                params_static = self.param_files_paths["Static"]
                raw_params_dyn = {
                    30: self.param_files_paths.get("Dynamic 30m"),
                    20: self.param_files_paths.get("Dynamic 20m"),
                    10: self.param_files_paths.get("Dynamic 10m"),
                    5:  self.param_files_paths.get("Dynamic 5m")
                }
                params_dyn = {k: v for k, v in raw_params_dyn.items() if v is not None}

            patient_folders = [f for f in main_path.iterdir() if f.is_dir() and f.name.lower().startswith("mp-")]
            
            if not patient_folders:
                print(f"No valid MP- folder found in {main_path}.")
                return

            print(f"Pipeline started. Found {len(patient_folders)} patient folders (MP-).")

            for mp_folder in patient_folders:
                try:
                    sub_id = int(mp_folder.name.split("-")[1])
                except (IndexError, ValueError):
                    print(f" Anomalous folder name format: {mp_folder.name}. Skipping...")
                    continue

                patient_path = mp_folder / f"Sub-{sub_id}"
                
                if not patient_path.exists():
                    print(f"\n [WARNING] Subfolder {patient_path.name} not found inside {mp_folder.name}. Skipping...")
                    continue

                engine = E7engine(path_js)
                sub = Patient(patient_path)
                sub.slices = sub.set_slices()

                if sub.valid_input():
                    print("\n" + "="*50)
                    print(f" Starting E7 tools for Sub: {sub.patient_id}")
                    print("="*50)
                    
                    if dyn_flag:
                        print("\n>>> Dynamic Recon")
                        for mins, p_path in params_dyn.items():
                            r_dyn = Recon(sub, "dynamic", p_path, acq_val=mins)
                            sub.set_recon(r_dyn)
                            if engine.process_recon(r_dyn):
                                r_dyn.run_patlak(engine)

                        print("\n>>> Static Recon (Finalize Dynamic Setup)")
                        r_stat = Recon(sub, "static", params_static)
                        sub.set_recon(r_stat)
                        
                        if engine.process_recon(r_stat):
                            batch_folder_static = r_stat.output_folder 
                            DICOM_files_static = list(batch_folder_static.glob("*-PSFTOF*.v-DICOM"))
                            
                            if DICOM_files_static:
                                path_flip_static = [r_stat.flip(f, sub.path_CT, SLICES_PER_FRAME=sub.slices, TOTAL_FRAMES=1) for f in DICOM_files_static]
                            else:
                                print(" [WARNING] No DICOM folder found for static recon.")
                            
                            # NOTA: Qui r_stat.move_results è stato rimosso in modo che la cartella mantenga 
                            # il nome originario '-Converted' fino a che i file parametrici non saranno tutti convertiti
                        else:
                            print(" Error in static recon ")
                            
                    else:
                        num_statics = self.num_static.get()
                        for i in range(num_statics):
                            slot_name = f"Static {i+1}"
                            print(f"\n>>> Static Recon: {slot_name}")
                            p_path = self.param_files_paths[slot_name]
                            
                            r_stat = Recon(sub, "static", p_path)
                            sub.set_recon(r_stat)
                            
                            if engine.process_recon(r_stat):
                                batch_folder_static = r_stat.output_folder
                                DICOM_files_static = list(batch_folder_static.glob("*-PSFTOF*.v-DICOM"))
                                
                                if DICOM_files_static:
                                    path_flip_static = [r_stat.flip(f, sub.path_CT, SLICES_PER_FRAME=sub.slices, TOTAL_FRAMES=1) for f in DICOM_files_static]
                                else:
                                    print(f" [WARNING] No DICOM folder found for {slot_name}.")
                                
                                # Per le recons puramente statiche multiple va benissimo spostare subito
                                new_folder = r_stat.move_results(patient_path, f"STATIC_{i+1}")
                                if new_folder:
                                    r_stat.output_folder = new_folder
                            else:
                                print(f" Error in {slot_name} recon ")

                    static_objs = sub.get_static_recons()
                    dynamic_objs = sub.get_dynamic_recons()

                    if static_objs and dynamic_objs:
                        print("\n>>> DICOM Conversion")
                        engine.postprocess_parametric(static_objs[0], dynamic_objs)

                        # RINOMINAZIONE FINALE: Solo ora, a lavoro finito, rinominiamo il -Converted in STATIC
                        new_folder = static_objs[0].move_results(patient_path, "STATIC")
                        if new_folder:
                            static_objs[0].output_folder = new_folder

                    print("\n" + "="*50)
                    print(f" E7 Pipeline ended with no errors for Sub: {sub.patient_id}")
                    print("="*50)
                else:
                    print(f"\n Errors detected for Sub-{sub_id}. Check required files.")
            
            self.root.after(0, lambda: messagebox.showinfo("Finished", "Reconstruction pipeline completed!"))
            
        except Exception as e:
            self.root.after(0, lambda err=e: messagebox.showerror("Pipeline Error", f"An error occurred during execution:\n{err}"))
        finally:
            self.root.after(0, lambda: self.btn_run.config(state="normal", text="Run Reconstruction"))


if __name__ == "__main__":
    root = tk.Tk()
    app = E7PipelineApp(root)
    root.mainloop()

