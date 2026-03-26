# E7 pipeline For DIRECT patlak recon

## About

Code for running E7 tools with an automatic pipeline. The code is structured in 4 classes: patient, recon, e7 engine and the population based input function. These 4 classe manages all E7 tools steps to run static, dynamic and patlak recon.

## Installation
* Install [Python](https://www.python.org/downloads/)
* Install [pip](https://pip.pypa.io/en/stable/installation/)
* Install [git](https://git-scm.com/book/en/v2/Getting-Started-Installing-Git)

## Useage
### To run pipeline with default settings:
python Main_class.py -p "path to working directory" -r "type of recon"

### To Perform preprocessing and execute E7 trough GUI run:
python Main_class_GUI.py 

### User options
* -p : Path for input data directory
* -r : type of reconstruction

### Warning: Reconstruction can be static or dynamic but PATLAK is available only when a dynamic recon is executed

## Input Data formatting
Subject input directory must contains 4 .ptd files and one folder containg the .ima files of a CT image.

* PET_CALIBRATION
* PET_COUNTRATE
* PET_LISTMODE
* PETCT_SPL
* CT folder


## To Do

* Final transmission of DICOM files via pynetdicom
