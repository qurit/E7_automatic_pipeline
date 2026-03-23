from pathlib import Path

class Patient:
    """
    The Class Patient defines a patient instance and checks if required files are stored in the right path.
    Fundamental Files:
    .ptd files:
        - PET_CALIBRATION
        - PET_COUNTRATE
        - PET_LISTMODE
        - PETCT_SPL
    CT Folder with .IMA files
    """
    Required_files = {"PET_CALIBRATION", "PET_COUNTRATE", "PET_LISTMODE", "PETCT_SPL"} ### Required files for running E7 tools

    def __init__(self, root_dir):
        """
        patient constructor
        """
        self.root = Path(root_dir) ### path to the folder with the required files
        self.patient_id = self.root.name 
        self.path_CT = self.root / "CT" 
        self.path_CT_zip = self.root.parent / "CT.zip" ### used for aorta segmentation
        ### This values will be created during the reconstruction
        self.slices = []
        self.reconstructions = []
    
    def valid_input(self):
        """
        This function verify if the required files for runing the E7 Recon are in self.root
        """
        target_dir = Path(self.root)
        if not target_dir.exists():
            print(f"Error no folder in the specified path: {target_dir}")
            return False

        print(f"Check folder: {target_dir}\n")
        all_checks_passed = True

        print("--- Checking .ptd files---")

        input_names = {

            "PET_CALIBRATION", 
            "PET_COUNTRATE", 
            "PET_LISTMODE", 
            "PETCT_SPL"
        }
        
        file_ptd = [f for f in target_dir.iterdir() if f.is_file() and f.suffix.lower() == '.ptd']
        
        found_names = set()
        for file in file_ptd:
            for req in input_names:
                if req in file.name:
                    found_names.add(req)

        missing = input_names - found_names

        if not missing:
            print(f"All .ptd inputs are available")
        else:
            print(f"Errors: missing .ptd files:")
            for m in missing:
                print(f"   - '{m}'")
            all_checks_passed = False

        print("\n--- Checking CT folder ---")
        folder_ct = target_dir / "CT"

        if not folder_ct.exists() or not folder_ct.is_dir():
            print("ERROR: sub-folder CT not found.")
            all_checks_passed = False
        else:
            files_ct = [
                f for f in folder_ct.iterdir() 
                if f.is_file() and f.suffix.lower() in ['.ima', '.dcm']
            ]

            if len(files_ct) > 0:
                print(f"Found CT folder with {len(files_ct)} .IMA files.")
            else:
                print("Error: CT folder is empty.")
                all_checks_passed = False

        print("-" * 30)
        if all_checks_passed:
            print("Valid Structure for E7")
            return True
        else:
            print("Missing inputs for analysis")
            return False

    def set_slices(self):
        """
        This function extract the number of slices of the CT. The number of slices are employed for PET recon
        """
        files = [f for f in self.path_CT.iterdir() if f.suffix.lower() in ['.ima', '.dcm', '.IMA']]
        self.slices = len(files)
        return self.slices

    def set_recon(self, recon_obj):
        """
        Recons are stored as attributes of the patient
        """
        self.reconstructions.append(recon_obj)
    
    def get_static_recon(self):
        """
        This function extract the static recon object
        """
        for r in self.reconstructions:
            if r.recon_type == "static": return r 
        return None
    
    def get_dynamic_recons(self):
        """
        This function extract the dynamic recons.
        """
        return [r for r in self.reconstructions if r.recon_type == "dynamic"]
