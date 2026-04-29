import subprocess
import shutil
from pathlib import Path
import os

class E7engine:
    """
    Class E7 manages all recon process:
    - Execute JSrecon
    - Execute .bat files followinf proper order: Histogramming, MakeUmap, Recon (PSTOF), IF2DICOM
    """
    def __init__(self, js_tool_path):
        """
        E7 engine constructor. the only required input is the path to JSrecon .bat files
        """
        self.js_tool_path = Path(js_tool_path)

    def process_recon(self, recon):
        """
        This function calls all defined function to execute the recon: from histrogramming to dicom slices.
        INPUT: recon object
        """
        if recon.recon_type == 'static':
            print(f"\n--- JSRecon: {recon.recon_type} ---")
        else:
            print(f"\n--- JSRecon: {recon.recon_type} ({recon.acq_val} min) ---")
        output_path = self._run_jsrecon(recon.patient.root, recon.params_path)
        if not output_path: return False
        
        recon.output_folder = output_path
        batch_dict = self.get_batch_files(output_path)
        if not batch_dict: return False

        self.run_bat(batch_dict["Histogramming"])
        self.run_bat(batch_dict["Makeumap"])
        
        for r_bat in batch_dict["Recons"]:
            self.run_bat(r_bat)

        ### required change in *-LM-00-PSFTOF.mhdr file to reconstruct PET with the same number of CT slices
        mhdr_files = list(output_path.glob("*-LM-00-PSFTOF.mhdr")) ### to use matchslice 
        if mhdr_files:
            recon_mhdr = mhdr_files[0]
            print(f" Modify header fot matching CT slices: {recon_mhdr.name}")
            self.modify_ctm(recon_mhdr)
        else:
            print(" [WARNING] File PSFTOF.mhdr not found in path.")
        
        self.run_bat(batch_dict["IF2Dicom"])

        return True

    def modify_ctm(self, path_mhdr):
        """
        This function performs the change in "*-LM-00-PSFTOF.mhdr" by adding _ctm.
        """
        def backup_original(path):
            base, ext = os.path.splitext(path)
            backup_path = f"{base}_original{ext}"
            if os.path.exists(path) and not os.path.exists(backup_path):
                os.rename(path, backup_path)
                print(f" [BACKUP] {os.path.basename(path)} -> {os.path.basename(backup_path)}")
                return backup_path
            elif os.path.exists(backup_path):
                return backup_path
            return None

        print("-" * 50)
        print(f"PROCESSING: {os.path.basename(path_mhdr)}")
        print("-" * 50)

        path_mhdr_backup = backup_original(path_mhdr)
        
        if path_mhdr_backup:
            try:
                with open(path_mhdr_backup, 'r', encoding='utf-8') as f:
                    lines = f.readlines()

                updated_lines = []

                for line in lines:
                    if ":=" in line and (".v" in line or ".v.hdr" in line):
                        
                        if "_ctm" not in line:
                            line = line.replace(".v.hdr", "TEMP_HDR")
                            line = line.replace(".v", "_ctm.v")
                            line = line.replace("TEMP_HDR", "_ctm.v.hdr")
                    
                    updated_lines.append(line)

                with open(path_mhdr, 'w', encoding='utf-8') as f:
                    f.writelines(updated_lines)
                
                print(f" [OK] {os.path.basename(path_mhdr)} aggiornato correttamente.")

            except Exception as e:
                print(f" [ERRORE] Durante la modifica: {e}")


    def _run_jsrecon(self, input_folder, params_path):
        """
        This function execute JSRecon .bat file
        """
        cmd = ["Cscript", "//nologo", str(self.js_tool_path), str(input_folder), str(params_path)]
        subprocess.run(cmd, check=True, cwd=input_folder.parent)
        
        converted_path = input_folder.parent / (input_folder.name + "-Converted")
        for sub in converted_path.iterdir():
            if sub.is_dir() and list(sub.glob("*.bat")):
                return sub
        return converted_path if list(converted_path.glob("*.bat")) else None

    def get_batch_files(self, target_dir_path, wanted_recons=["PSFTOF"]):
        """
        This function return the list of all .bat files in the output folder
        """
        target_dir = Path(target_dir_path)
        res = {"Histogramming": None, "Makeumap": None, "IF2Dicom": None, "Recons": []}
        
        for bat in target_dir.glob("*.bat"):
            n = bat.name.upper()
            if "HISTOGRAMMING" in n: res["Histogramming"] = bat
            elif "MAKEUMAP" in n: res["Makeumap"] = bat
            elif "IF2DICOM" in n: res["IF2Dicom"] = bat
            elif any(w.upper() in n for w in wanted_recons):
                res["Recons"].append(bat)
        return res

    def run_bat(self, bat_path):
        """
        This function runs the .bat files found in path
        """
        subprocess.run([str(bat_path)], shell=True, check=True, cwd=bat_path.parent)

    def postprocess_parametric(self, static_recon, dynamic_recons):
            """
            """
            if not static_recon or not static_recon.output_folder:
                print(" ERROR in static recon.")
                return

            batch_folder_static = static_recon.output_folder
            parametric_tags = ["ki", "dv"]
            all_durations = ["_30",  "_20", "_10", "_5"]

            print(f"\n>>> moving parametric files to static recon folder for DICOM conversion: {batch_folder_static.name}")

            for dyn_recon in dynamic_recons:
                acq_val = dyn_recon.acq_val
                dyn_folder = dyn_recon.final_folder
                
                print(f"\n--- Processing PATLAK Recon with {acq_val} min ---")
                
                files_to_clean = []
                for tag in parametric_tags:
                    for file_path in dyn_folder.glob(f"*{tag}*"):
                        dest_path = batch_folder_static / file_path.name
                        shutil.copy2(str(file_path), str(dest_path))
                        files_to_clean.append(dest_path)
                        print(f" Preparing {file_path.name} -> {batch_folder_static.name}")

               
                files_stat = self.get_batch_files(batch_folder_static)
                
                if files_stat and files_stat.get('IF2Dicom'):
                    print(f" Executing IF2Dicom for {acq_val} min...")
                    
                    bat_path = files_stat['IF2Dicom']
                    self.run_bat(bat_path)
                    
                    dicom_dirs = [d for d in batch_folder_static.glob("*DICOM*") if d.is_dir()]
                    
                    for d_dir in dicom_dirs:
                        is_parametric = any(tag in d_dir.name.lower() for tag in parametric_tags)
                        already_processed = any(dur in d_dir.name for dur in all_durations) or "FLIPPED" in d_dir.name

                        if is_parametric and not already_processed:
                            try:
                                path_static_dur = batch_folder_static / f"{d_dir.name}_{acq_val}"
                                if path_static_dur.exists():
                                    shutil.rmtree(str(path_static_dur))
                                
                                shutil.move(str(d_dir), str(path_static_dur))
                                print(f": {path_static_dur.name}")

                          
                                path_ct = static_recon.patient.path_CT
                                result_flip = static_recon.flip(path_static_dur, path_ct, SLICES_PER_FRAME=static_recon.patient.slices, TOTAL_FRAMES=1)
                                path_flipped = Path(result_flip)
                                
                                final_name = f"{d_dir.name}_FLIPPED_{acq_val}"
                                final_flipped_path = batch_folder_static / final_name
                                
                                if final_flipped_path.exists():
                                    shutil.rmtree(str(final_flipped_path))
                                    
                                shutil.move(str(path_flipped), str(final_flipped_path))
                                print(f"{final_flipped_path.name}")

                            except Exception as e:
                                print(f"Error in {d_dir.name}: {e}")

                for f in files_to_clean:
                    if f.exists():
                        prefix = str(f.stem) 
                        if prefix.endswith('.v'): prefix = prefix[:-2]
                        
                        for extra_file in batch_folder_static.glob(f"{prefix}*"):
                            if extra_file.is_file():
                                try:
                                    extra_file.unlink()
                                except Exception as e:
                                    print(f"   -> Files not found {extra_file.name}: {e}")

