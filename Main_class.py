from pathlib import Path
from Patient import Patient
from Recon import Recon
from E7_Engine import E7engine
import argparse

if __name__ == "__main__":
    
    parser = argparse.ArgumentParser(description="E7 Pipeline for MultiParametric Study")
    
    parser.add_argument(
        '-p', '--path', 
        type=str, 
        default="C:/Users/mmureddu/Multiparametric", 
        help="Path to Multiparametric Folder"
    )

    parser.add_argument(
        '-r', '--recon', 
        type=str, 
        default="Dynamic",
        choices=["Dynamic", "Static"],
        help="Type of recon: 'Dynamic' or 'Static'"
    )
    
    args = parser.parse_args()
    
    main_path = Path(args.path)
    recon_type = args.recon
    dyn_flag = (recon_type.lower() == "dynamic")
    
    if not main_path.exists():
        print(f"The Path does not exist")
        exit(1)

    print(f"Current Work directory: {main_path}")
    
    path_js = "C:/JSRecon12/JSRecon12.js"

    if dyn_flag:
        
        params_dyn = {

            30: r"E:\JSRecon_params_dynamic_30.txt",
            10: r"E:\JSRecon_params_dynamic_10.txt",
            5:  r"E:\JSRecon_params_dynamic_5.txt"
        }

    params_static = r"E:\JSRecon_params_static.txt"

    patient_folders = list(main_path.glob("*MP-*")) ### data from Multiparametric study
    subject_ids = [int(folder.name.split("-")[1]) for folder in patient_folders]

    for sub_id in subject_ids:

        engine = E7engine(path_js)
        sub = Patient(main_path / f"MP-{sub_id}/Sub-{sub_id}")
        sub.slices = sub.set_slices() ### For matching slices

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

            print("\n>>> Static Recon (10 mins)")
            r_stat = Recon(sub, "static", params_static)
            sub.set_recon(r_stat)
            
            if engine.process_recon(r_stat):
                
                batch_folder_static = r_stat.output_folder 
                
                DICOM_files_static = list(batch_folder_static.glob("*-PSFTOF*.v-DICOM"))
                if DICOM_files_static:
                    path_flip_static = [r_stat.flip(f, sub.path_CT, SLICES_PER_FRAME=sub.slices, TOTAL_FRAMES=1) for f in DICOM_files_static]
                    print(f" Flipped performed on static recon data.")
                else:
                    print(" [WARNING] No DICOM folder.")
            else:
                print(" Error in static recon ")

            static_obj = sub.get_static_recon()
            dynamic_objs = sub.get_dynamic_recons()

            if static_obj and dynamic_objs:
                print("\n>>> DICOM Conversion")
                engine.postprocess_parametric(static_obj, dynamic_objs)

            print("\n" + "="*50)
            print(f" E7 Pipeline ended with no errors: {sub.patient_id}")
            print("="*50)
        else:
            print("\n Errors detected. Checks required files")
