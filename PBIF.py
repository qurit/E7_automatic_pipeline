import os
import pandas as pd
import pydicom
from concurrent.futures import ThreadPoolExecutor, as_completed
import numpy as np
import shutil
from datetime import datetime
import SimpleITK as sitk
from pathlib import Path

class PBIF:
    def __init__(self, patient, pbif_csv_path, acq_val=None):
        self.patient = patient
        self.pbif_path = Path(pbif_csv_path)
        self.acq_val = acq_val  
        self.TAC = None
        self.output_bif = None

    def extract_frame_duration(self, dicom_file: Path) -> float:
        """
        This fucntion extracts the Actual Frame Duration from the DICOM file.
        """
        ds = pydicom.dcmread(dicom_file, stop_before_pixels=True)
        try:
            actual_frame_duration = ds.ActualFrameDuration
            return actual_frame_duration
        except Exception as e:
            raise RuntimeError(f"Error extracting duration from {dicom_file}: {e}")

    def remove_nii_gz(self, filename):
        if filename.endswith(".nii.gz"):
            return filename[:-7] 
        else:
            return os.path.splitext(filename)[0]

    def extract_metadata(self, filepath):
        """
        This function extracts metadata from DICOM files
        """
        try:
            ds = pydicom.dcmread(filepath, stop_before_pixels=True) 
            return {
                "slice_id":  getattr(ds, "InstanceNumber", None),
                "slice_location": getattr(ds, "SliceLocation", None),
                "acquisition_time": getattr(ds, "AcquisitionTime", None),
                "acquisition_date": getattr(ds, "AcquisitionDate", None),
                "actual_frame_duration [s]": getattr(ds, "ActualFrameDuration", None)/1000,
                "patient_name": str(getattr(ds, "PatientName", "")),
                "slice_thickness": getattr(ds, "SliceThickness", None),
                "path": filepath
            }
        except Exception as e:
            return None

    def file_info(self, folder_path, acq):
        """
        This function return a csv file containg the metadata info. Will be used for extract TAC from aorta
        """
        files = [os.path.join(folder_path, f) for f in os.listdir(folder_path) if f.endswith(".dcm")]
        
        results = []
        with ThreadPoolExecutor(max_workers=8) as executor:
            futures = [executor.submit(self.extract_metadata, f) for f in files]
            for future in as_completed(futures):
                res = future.result()
                if res:
                    results.append(res)
        
        df = pd.DataFrame(results)

        df["acquisition_time"] = pd.to_datetime(
            df["acquisition_time"], 
            format="%H%M%S.%f"
        )

        df["acquisition_time"] = df["acquisition_time"].dt.time
        df_final =  df.sort_values(by = ['acquisition_time','slice_location'], ascending = [True, False]).reset_index(drop=True)
        df_final["frame_id"] = df_final.groupby("acquisition_time", sort = False).ngroup() + 1

        out_csv = Path(self.patient.root.parent) / f"{self.patient.patient_id}_{acq}.csv"
        df_final.to_csv(out_csv, index=False)

        return df_final

    def resample_mask(self, df_info, CT_mask_path):
        """
        This functions performs resampling from CT to PET
        """
        k = 2
        resampled_name = CT_mask_path.name.replace(".nii.gz", "_resampled.nii.gz")
        resampled_path = CT_mask_path.with_name(resampled_name)

        frame_1_path = df_info[df_info['frame_id']==k]['path']
        temp_frame_folder = Path(self.patient.root) / f"temp_{k:03d}"
        temp_frame_folder.mkdir(parents=True, exist_ok=True)

        for f in frame_1_path:
            shutil.copy(f, temp_frame_folder)

        reader = sitk.ImageSeriesReader()
        img_names = reader.GetGDCMSeriesFileNames(str(temp_frame_folder))
        reader.SetFileNames(img_names)
        image = reader.Execute()
        
        shutil.rmtree(temp_frame_folder)

        ct_mask = sitk.ReadImage(str(CT_mask_path))

        resampled_mask = sitk.Resample(ct_mask,
                                    image.GetSize(),
                                    sitk.Transform(),                
                                    sitk.sitkNearestNeighbor,       
                                    image.GetOrigin(),
                                    image.GetSpacing(),
                                    image.GetDirection(),
                                    0,                                
                                    ct_mask.GetPixelID())

        sitk.WriteImage(resampled_mask, str(resampled_path))
        return str(resampled_path)

    def extracting_TAC(self, folder_path, CT_mask_path, output_path):
        """
        This functions extract TAC from aorta and scales the PBIF to the aorta TAC
        """
        output_path = Path(output_path)
        if output_path.exists():
            print(f"\n[SKIP] {output_path.name} already in path...")
            return str(output_path)

        print('Extracting TACs...')

        df_info = self.file_info(folder_path, self.acq_val)
        aorta_path = self.resample_mask(df_info, CT_mask_path)
        
        aorta_img_obj = sitk.ReadImage(aorta_path)
        aorta_array = sitk.GetArrayFromImage(aorta_img_obj)

        frame_ids = sorted(df_info['frame_id'].unique())
        rows = []

        dcm_first_files = [df_info[df_info['frame_id'] == fid]['path'].iloc[0] for fid in frame_ids]
        frame_durations = np.array([self.extract_frame_duration(f) for f in dcm_first_files]) / 1000
        time_min = np.cumsum(frame_durations) / 60

        for idx, frame_id in enumerate(frame_ids):
            frame_paths = df_info[df_info['frame_id'] == frame_id]['path']
            temp_tac_folder = Path(self.patient.root) / f"temp_tac_{frame_id:03d}"
            
            if temp_tac_folder.exists(): 
                shutil.rmtree(temp_tac_folder)
            temp_tac_folder.mkdir(parents=True, exist_ok=True)
            
            for f in frame_paths:
                shutil.copy(f, temp_tac_folder)
                
            reader_tac = sitk.ImageSeriesReader()
            dicom_names = reader_tac.GetGDCMSeriesFileNames(str(temp_tac_folder))
            reader_tac.SetFileNames(dicom_names)
            pet_img = reader_tac.Execute()
            pet_vol = sitk.GetArrayFromImage(pet_img)
            
            shutil.rmtree(temp_tac_folder)

            values = pet_vol[aorta_array == 1]
            
            if values.size > 0:
                rows.append({
                    'time [min]': time_min[idx],
                    'frame': frame_id,
                    'region_id': 1,
                    'region_name': 'Aorta',
                    'value': np.mean(values),
                    'std': np.std(values)
                })

            print(f"Processed frame {frame_id}")

        df_results = pd.DataFrame(rows)
        out_csv = Path(self.patient.root.parent) / "Seg_masks" / f"TACs_results_{self.acq_val}.csv"
        out_csv.parent.mkdir(parents=True, exist_ok=True)
        df_results.to_csv(out_csv, index=False)
        print(f"Results saved: {out_csv}")

        input_data = np.genfromtxt(self.pbif_path, delimiter=',', skip_header=1, ndmin=2)
        input_time_min = input_data[:, 0]/60 
        pbif = input_data[:, 1]
        time = df_results['time [min]'].to_numpy()
        value = df_results['value'].to_numpy()

        shift = 35

        if self.acq_val == 30:
            delay = 35
            dur = 5
        elif self.acq_val == 10:
            delay = 55
            dur = 2.5
        else:
            delay = 60
            dur = 1

        stime = time + delay

        #### PBIF
        auc_aif_patient = np.trapezoid(value, x=stime)
        pbif_at_frame = np.interp(stime, input_time_min, pbif)
        auc_pbif = np.trapezoid(pbif_at_frame, x=stime)
        
        scale_factor = auc_aif_patient / auc_pbif
        pbif_corrected = pbif * scale_factor

        input_time_shifted = (input_time_min*60) - (shift * 60)
        mask = input_time_shifted <= 1800
        input_time_shifted = input_time_shifted[mask]
        pbif_corrected = pbif_corrected[mask]

        df_input_function = pd.DataFrame({
            'time_sec': input_time_shifted, 
            'activity_bq_ml': pbif_corrected
        })

        df_input_function.to_csv(output_path, index=False, header=False)

        return str(output_path)