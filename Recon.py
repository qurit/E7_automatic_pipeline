from pathlib import Path
from PBIF import PBIF
import os
import pydicom
import time
import shutil

class Recon:
    """
    The Recon initialize the recon object which is cretaed trough the E7 Engine. 
    """
    def __init__(self, patient, recon_type, params_path, acq_val=None):
        """
        Recon constructor.
        """
        self.patient = patient
        self.recon_type = recon_type.lower() ### Recon can be static or dynamic
        self.params_path = Path(params_path) ### Params file with E7 specifications
        self.acq_val = acq_val  ### Time interval used for Patlak
        self.output_folder = None ### Will be created by E7 Engine
        self.final_folder = None ### Will be created after PATLAK recon

    def run_patlak(self, engine):
        """
        This function runs PATLAK direct recon.
        It performs different steps of PATLAK analysis:
        - aorta segmentation with Total segmentator if the aorta mask is not in path
        - extraction of activity (BQ/ml) from the aorta
        - PBIF scaling to activity values
        - Modification of sino.mhdr and recon .bat file to abilitate the patlak recon
        INPUT: E7 Engine 
        OUTPUT: Ki (PATLAK SLOPE) and Dv (PATLAK Intercept)
        """
        if self.recon_type != "dynamic":
            return False

        frames_map = {30: 6, 10: 4, 5: 5} ### Different rebinning for the histrogram (following Multiparametric study)
        total_frames = frames_map.get(self.acq_val, 1)

        print(f"\n=== Patlak analysis: {self.acq_val} min ===")
        
        dicom_matches = list(self.output_folder.glob("*-LM-00-PSFTOF-DICOM"))
        if not dicom_matches:
            print(f" No DICOM in path {self.output_folder}")
            return False

        DICOM_files = dicom_matches[0] ### Path to DICOM Folder
        
        ### If PET and CT have opposite directions
        path_data_flip = self.flip(DICOM_files, self.patient.path_CT, 
                              SLICES_PER_FRAME= self.patient.slices, TOTAL_FRAMES=total_frames)
        
        sub_id = str(self.patient.patient_id)
        n_id = sub_id.split('-')[1]

        sub_input_folder = Path(self.patient.root.parent)
        aorta = Path(sub_input_folder / "Seg_masks" / "aorta.nii.gz")
        
        if not aorta.exists():
            out_dir_mask = Path(self.TS(self.patient))
            aorta = out_dir_mask / "aorta.nii.gz"

        bif_path_target = self.output_folder / "bif.csv"

        ### PBIF class constructor 
        pbif_processor = PBIF(
            patient=self.patient, 
            pbif_csv_path= self.patient.root.parent.parent / "PBIF_pypatlak.csv",
            acq_val=self.acq_val
        )

        ### PBIF extraction
        pbif_processor.extracting_TAC(
            folder_path=path_data_flip, 
            CT_mask_path=aorta, 
            output_path=bif_path_target
        )
        
        try:
            batch_dict = engine.get_batch_files(self.output_folder)
            mhdr_input = list(self.output_folder.glob("*-sino.mhdr"))[0]
            bat_dyn = batch_dict['Recons'][0]

            self.modify_file(str(mhdr_input), str(bat_dyn))
            engine.run_bat(bat_dyn)
            
            final_dyn_path = self.move_results(self.patient.root, f"DYNAMIC_{self.acq_val}")
            
            if final_dyn_path:
                sottocartelle = list(Path(final_dyn_path).glob("*-LM-00"))
                
                if sottocartelle:
                    self.final_folder = sottocartelle[0]
                    print(f" Final Recon saved in: {self.final_folder}")
                else:
                    print(f" [WARNING] No Folder '*-LM-00' found in {final_dyn_path}")
            else:
                print(f" Erorr in DYNAMIC_{self.acq_val}")
            
        except Exception as e:
            print(f" PATLAK Error: {e}")

    def TS(self, patient):
        """
        This function perfroms the aorta segmentation by executing TOTAL SEGMENTATOR
        INPUT: Patient
        OUTPUT: aorta segmentation mask
        """
        input_file = str(patient.path_CT_zip)

        sub_input_folder = Path(self.patient.root)
    
        output_dir = sub_input_folder / "Seg_masks"

        os.makedirs(output_dir, exist_ok=True)

        command = (
            
            f'totalSegmentator '
            f'-i "{input_file}" '
            f'-o "{output_dir}" '
            f'-ta heartchambers_highres '
            f'--nr_thr_resamp 1 '
            f'--nr_thr_saving 1 '
            f'--device gpu'
        )

        print("Esecuzione comando:")
        print(command)

        start_time = time.time()
        exit_code = os.system(command)
        end_time = time.time()

        if exit_code == 0:
            print(f"\nSUCCESS! Finito in {end_time - start_time:.2f} secondi.")
            return str(output_dir)
        else:
            print("\nERRORE: crash multiprocessing Windows (pipe overflow).")
            return 0

    def check_if_flip_needed(self, ct_folder, input_folder):
        """
        This function checks if PET and CT have the same orientations
        """
        def get_z_bounds(folder):
            slices = []
            for f in os.listdir(folder):
                if f.lower().endswith(('.dcm', '.v-dicom', '')) and not f.startswith('.'):
                    try:
                        ds = pydicom.dcmread(os.path.join(folder, f), stop_before_pixels=True)
                        if hasattr(ds, "ImagePositionPatient") and hasattr(ds, "InstanceNumber"):
                            slices.append((int(ds.InstanceNumber), float(ds.ImagePositionPatient[2])))
                    except Exception:
                        continue
            
            if not slices:
                return None, None

            slices.sort(key=lambda x: x[0])
            return slices[0][1], slices[-1][1]

        ct_start, ct_end = get_z_bounds(ct_folder)
        pet_start, pet_end = get_z_bounds(input_folder)

        if ct_start is None or pet_start is None:
            print("ERROR in reading geometric data from folders")
            return False

        ct_delta = ct_end - ct_start
        pet_delta = pet_end - pet_start

        print(f"--- Geometric analysis ---")
        print(f"CT  dZ: {ct_delta:.3f} (from {ct_start:.3f} to {ct_end:.3f})")
        print(f"PET dZ: {pet_delta:.3f} (from {pet_start:.3f} to {pet_end:.3f})")

        if (ct_delta * pet_delta) < 0:
            print("Opposite direction: PET must be flipped.")
            return True
        else:
            print("Coherent Direction.")
            return False

    def flip(self, input_folder,ct_folder, SLICES_PER_FRAME = None, TOTAL_FRAMES = 6):
        """
        This fucntion perfroms the flip to PET to follow CT orientation.
        """
        if SLICES_PER_FRAME is None:
            SLICES_PER_FRAME = self.patient.slices

        if self.check_if_flip_needed(ct_folder, input_folder):

            output_folder = input_folder.with_name(input_folder.name + "_FLIPPED")

            if output_folder.exists():
                print("Already Flipped")
                return str(output_folder)

            os.makedirs(output_folder, exist_ok=True)

            print(f"Loading {SLICES_PER_FRAME * TOTAL_FRAMES}...")
            all_slices = []
            for f in os.listdir(input_folder):
                if f.startswith('.'): continue
                path = os.path.join(input_folder, f)
                try:
                    ds = pydicom.dcmread(path)
                    all_slices.append(ds)
                except: continue

            all_slices.sort(key=lambda x: int(x.InstanceNumber))

            if len(all_slices) != SLICES_PER_FRAME * TOTAL_FRAMES:
                print(f"Mismath {len(all_slices)}...")

            print("Processing...")

            global_instance_counter = 1

            for frame_idx in range(TOTAL_FRAMES):

                start_idx = frame_idx * SLICES_PER_FRAME
                end_idx = (frame_idx + 1) * SLICES_PER_FRAME
                frame_block = all_slices[start_idx:end_idx]
                
            
                frame_block.sort(key=lambda x: float(x.ImagePositionPatient[2]))
                pixels_from_head_to_feet = [s.pixel_array for s in frame_block]
                
            
                frame_block.sort(key=lambda x: float(x.ImagePositionPatient[2]), reverse=True)
                
                for i, ds in enumerate(frame_block):
                
                    ds.PixelData = pixels_from_head_to_feet[i].tobytes()
                    
                    ds.InstanceNumber = global_instance_counter
                    
                    filename = f"Slice-{global_instance_counter:06d}.dcm"
                    ds.save_as(os.path.join(output_folder, filename))
                    
                    global_instance_counter += 1
                
            print(f"\n--- Flipped Completed ---")
            print(f"Dynamic scan saved in: {output_folder}")
            return str(output_folder)
        else:
            print("No Flipped")
            return str(input_folder)

    def modify_file(self, path_mhdr, path_bat):

        """
       This function modify the sino.mhdr file and recon .bat file to allow the patlak recon.
       INPUT: original .mdhr and .bat file
       OUTPUT: modified .mdhr and .bat file
        
        """
        
        def backup_original(path):
            """
            This function checks if modification is needed
            """
            base, ext = os.path.splitext(path)
            backup_path = f"{base}_original{ext}"
            if os.path.exists(path) and not os.path.exists(backup_path):
                os.rename(path, backup_path)
                print(f" [BACKUP] {os.path.basename(path)} -> {os.path.basename(backup_path)}")
                return backup_path
            elif os.path.exists(backup_path):
                print(f" [INFO] Backup alredy in path: {os.path.basename(backup_path)}")
                return backup_path
            return None

        print("-" * 50)
        print(f"PROCESSING: {os.path.basename(path_mhdr)} AND {os.path.basename(path_bat)}")
        print("-" * 50)

        path_mhdr_backup = backup_original(path_mhdr)
        
        if path_mhdr_backup:
            try:
                with open(path_mhdr_backup, 'r', encoding='utf-8') as f:
                    lines = f.readlines()

                new_lines_mhdr = []
                row = "%sinogram type:=step and shoot\n" #### Required modification
                inside_general_data = False
                inserted_row = False

                for line in lines:
                    strip_line = line.strip()
                    if "!GENERAL DATA:=" in strip_line:
                        inside_general_data = True
                        new_lines_mhdr.append(line)
                        continue

                    new_section = ("%DATA MATRIX DESCRIPTION:=" in strip_line or 
                                (inside_general_data and strip_line.startswith("!")))

                    if inside_general_data and new_section and not inserted_row:
                        if new_lines_mhdr and not new_lines_mhdr[-1].strip():
                            new_lines_mhdr.insert(-1, row)
                        else:
                            new_lines_mhdr.append(row)
                        inserted_row = True
                        inside_general_data = False

                    new_lines_mhdr.append(line)

                with open(path_mhdr, 'w', encoding='utf-8') as f:
                    f.writelines(new_lines_mhdr)
                print(f" [MODIFIED] {os.path.basename(path_mhdr)}")

            except Exception as e:
                print(f"Error in MDHR: {e}")

        path_bat_backup = backup_original(path_bat)

        if path_bat_backup:
            try:
                with open(path_bat_backup, 'r', encoding='utf-8') as f:
                    lines = f.readlines()

                last_cmd = -1
                for i, line in enumerate(lines):
                    if line.strip().startswith("set cmd="):
                        last_cmd = i
                
                if last_cmd != -1:
                    lines.insert(last_cmd + 1, "set cmd= %cmd% --if bif.csv\n") ### adding PBIF to the path
                    
                    with open(path_bat, 'w', encoding='utf-8') as f:
                        f.writelines(lines)
                    print(f" [MODIFIED] {os.path.basename(path_bat)}")
                else:
                    print(f"No cmd was found in {path_bat_backup}.")

            except Exception as e:
                print(f"Error in BAT: {e}")

    def move_results(self, data_path, label):
        """
        This function rename the output folder (-Converted) after PATLAK recon to avoid overwrtiting of the output folder
        """
        origin = Path(data_path).parent / (Path(data_path).name + "-Converted")
        destination = Path(data_path).parent / (Path(data_path).name + f"_{label}")
        
        if origin.exists():
            if destination.exists():
                shutil.rmtree(destination)
            shutil.move(str(origin), str(destination))
            print(f"--- Risultati {label} spostati in: {destination.name} ---")
            return destination
        return None
