#!/usr/bin/env python
# -*- coding: utf-8 -*-
# -----------------------------------------------------------------------------
#   Copyright (C) 2006-2021 University of Dundee. All rights reserved.
#
#
#   This program is free software; you can redistribute it and/or modify
#   it under the terms of the GNU General Public License as published by
#   the Free Software Foundation; either version 2 of the License, or
#   (at your option) any later version.
#   This program is distributed in the hope that it will be useful,
#   but WITHOUT ANY WARRANTY; without even the implied warranty of
#   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#   GNU General Public License for more details.
#
#   You should have received a copy of the GNU General Public License along
#   with this program; if not, write to the Free Software Foundation, Inc.,
#   51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.
#
# ------------------------------------------------------------------------------

"""
This script will add new technical metadata to images according to a custom configuration file.
"""

# @author Jens Wendt
# <a href="mailto:jens.wendt@uni-muenster.de">jens.wendt@uni-muenster.de</a>
# @version 1

from curses import version
import json
import copy
import re

import omero.scripts as scripts
from omero.gateway import BlitzGateway
import omero

# special imports
from omero.rtypes import rint, rlong, rstring, robject, rfloat, rdouble, wrap
from omero.model import InstrumentI, MicroscopeI, ObjectiveI, ObjectiveSettingsI \
    , LengthI, DetectorI, DetectorSettingsI
from omero.model.enums import UnitsLength
from omero.model.enums import UnitsTime


# get the config file and parse it as json
CONFIG_PATH = "/opt/omero/metadata_script_config.json"



def set_new_metadata(conn, script_params, config):

    update_service = conn.getUpdateService()
    #types_service = conn.getTypesService()
    query_service = conn.getQueryService()
    overwrite = script_params["Overwrite_existing_technical_metadata"]

    # get Image IDs
    image_ids = get_image_ids(conn, script_params)

#############
# Main Loop #
#############

    for image_id in image_ids:
        # get original metadata of the image
        structured_annotations = get_original_metadata(image_id, conn)

        # resolve dynamic section
        resolved_dynamic, missing_dynamic = match_dynamic_metadata(structured_annotations,config.get("Dynamic", {}))

        # merge with static section (failsafe enabled)
        merged_metadata, conflicts = merge_static_dynamic_metadata(config.get("Static", {}),resolved_dynamic)

        # debug
        print("merged_metadata:\n", merged_metadata)

        #start with the instrument which links all together
        image = conn.getObject("Image", image_id)
        # get the InstrumentI object
        instrument = image.getInstrument()._obj
        # if no instrument exists, create a new one
        if not instrument:
            instrument = InstrumentI()

        ##############
        # Microscope #
        ##############
        existing_metadata = {}
        microscope = instrument.getMicroscope()
        if microscope:
            existing_metadata = get_existing_microscope_metadata(microscope)
        if not microscope:
            microscope = MicroscopeI()
        
        # simply overwrite everything
        if overwrite and microscope:
            for key, value in merged_metadata.get("Microscope", {}).items():
                if key == "Manufacturer":
                    microscope.setManufacturer(wrap(value))
                elif key == "Model":
                    microscope.setModel(wrap(value))
                elif key == "Type":
                    # weirdly this seems to be the most elegant/quick way to get the type object from the enums
                    mtype = query_service.findByQuery("from MicroscopeType as t where lower(t.value) like lower('%s')" % value, None)
                    microscope.setType(mtype)
                elif key == "Version":
                    microscope.setVersion(rint(int(value)))
                elif key == "LotNumber":
                    microscope.setLotNumber(wrap(value))
                elif key == "SerialNumber":
                    microscope.setSerialNumber(wrap(value))
                else:
                    print(f"There is no attribute '{key}' for Microscope in the OME model."
                        " Please check your configuration file and the OME data model documentation.")
                    
        # check if it exists and keep existing values
        # but fill empty attributes
        elif not overwrite and microscope:
            for key, value in merged_metadata.get("Microscope", {}).items():
                if key == "Manufacturer" and existing_metadata["Manufacturer"] is None:
                    microscope.setManufacturer(wrap(value))
                elif key == "Model" and existing_metadata["Model"] is None:
                    microscope.setModel(wrap(value))
                elif key == "Type" and existing_metadata["Type"] is None:
                    # weirdly this seems to be the most elegant/quick way to get the type object from the enums
                    mtype = query_service.findByQuery("from MicroscopeType as t where lower(t.value) like lower('%s')" % value, None)
                    microscope.setType(mtype)
                elif key == "Version" and existing_metadata["Version"] is None:
                    microscope.setVersion(rint(int(value)))
                elif key == "LotNumber" and existing_metadata["LotNumber"] is None:
                    microscope.setLotNumber(wrap(value))
                elif key == "SerialNumber" and existing_metadata["SerialNumber"] is None:
                    microscope.setSerialNumber(wrap(value))
                else:
                    print(f"There is no attribute '{key}' for Microscope in the OME model."
                        " Please check your configuration file and the OME data model documentation.")
        # save the (changed) microscope
        microscope = update_service.saveAndReturnObject(microscope)
        # link it to the instrument
        instrument.setMicroscope(microscope)

        ##############
        # Detectors  #
        ##############
        detectors = instrument.copyDetector()
        existing_metadata = {}
        detectors_exist = False
        if detectors:
            if len(detectors) > 1:
                print(f"Warning: More than one detector found for image {image_id}."
                      " The script will (for now) only update the first one.")
                # for detector in detectors:
                #     existing_metadata[detector.name] = get_existing_detector_metadata(detector)
            detectors_exist = True
            detector = detectors[0]
            existing_metadata = get_existing_detector_metadata(detector)
        if not detectors:
            # for now just assume one Detector
            detector = DetectorI()

        # simply overwrite everything
        if overwrite and detector:
            for key, value in merged_metadata.get("Detector", {}).items():
                if key == "Manufacturer":
                    detector.setManufacturer(wrap(value))
                elif key == "Model":
                    detector.setModel(wrap(value))
                elif key == "Type":
                    # weirdly this seems to be the most elegant/quick way to get the type object from the enums
                    dtype = query_service.findByQuery("from DetectorType as t where lower(t.value) like lower('%s')" % value, None)
                    detector.setType(dtype)
                elif key == "Version":
                    detector.setVersion(rint(int(value)))
                elif key == "LotNumber":
                    detector.setLotNumber(wrap(value))
                elif key == "SerialNumber":
                    detector.setSerialNumber(wrap(value))
                elif key == "Voltage":
                    detector.setVoltage(rdouble(float(value)))
                elif key == "Gain":
                    detector.setGain(rdouble(float(value)))
                elif key == "OffsetValue":
                    detector.setOffsetValue(rdouble(float(value)))
                    detector.setZoom(rdouble(float(value)))
                elif key == "AmplificationGain":
                    detector.setAmplificationGain(rdouble(float(value)))

        # check if it exists and keep existing values
        # but fill empty attributes
        elif not overwrite and detector:
            for key, value in merged_metadata.get("Detector", {}).items():
                if key == "Manufacturer" and existing_metadata["Manufacturer"] is None:
                    detector.setManufacturer(wrap(value))
                elif key == "Model" and existing_metadata["Model"] is None:
                    detector.setModel(wrap(value))
                elif key == "Type" and existing_metadata["Type"] is None:
                    # weirdly this seems to be the most elegant/quick way to get the type object from the enums
                    dtype = query_service.findByQuery("from DetectorType as t where lower(t.value) like lower('%s')" % value, None)
                    detector.setType(dtype)
                elif key == "Version" and existing_metadata["Version"] is None:
                    detector.setVersion(rint(int(value)))
                elif key == "LotNumber" and existing_metadata["LotNumber"] is None:
                    detector.setLotNumber(wrap(value))
                elif key == "SerialNumber" and existing_metadata["SerialNumber"] is None:
                    detector.setSerialNumber(wrap(value))
                elif key == "Voltage" and existing_metadata["Voltage"] is None:
                    detector.setVoltage(rdouble(float(value)))
                elif key == "Gain" and existing_metadata["Gain"] is None:
                    detector.setGain(rdouble(float(value)))
                elif key == "OffsetValue" and existing_metadata["OffsetValue"] is None:
                    detector.setOffsetValue(rdouble(float(value)))
                elif key == "Zoom" and existing_metadata["Zoom"] is None:
                    detector.setZoom(rdouble(float(value)))
                elif key == "AmplificationGain" and existing_metadata["AmplificationGain"] is None:
                    detector.setAmplificationGain(rdouble(float(value)))

        # save the (possible) changes
        detector = update_service.saveAndReturnObject(detector)
        # replace the first detector of the array with the new one
        if detectors_exist:
            detectors[0] = detector
        else:
            detectors = [detector]
        # link it all back to the instrument
        instrument.addAllDetectorSet(detectors)

        ##############
        # Objectives #
        ##############
        objectives = instrument.copyObjective()
        existing_metadata = {}
        if objectives:
            if len(objectives) > 1:
                print(f"Warning: More than one objective found for image {image_id}."
                      " The script will (for now) only update the first one.")
            # for objective in objectives:
            #     existing_metadata[objective.name] = get_existing_objective_metadata(objective)
            objectives_exist = True
            objective = objectives[0]
            existing_metadata = get_existing_objective_metadata(objectives[0])
        if not objectives:
            objectives_exist = False
            # for now just assume one Objective
            objective = ObjectiveI()

        # simply overwrite everything
        if overwrite and objective:
            for key, value in merged_metadata.get("Objective", {}).items():
                if key == "Manufacturer" :
                    objective.setManufacturer(wrap(value))
                elif key == "Model":
                    objective.setModel(wrap(value))
                elif key == "Version":
                    objective.setVersion(rint(int(value)))
                elif key == "LotNumber":
                    objective.setLotNumber(wrap(value))
                elif key == "SerialNumber":
                    objective.setSerialNumber(wrap(value))
                elif key == "LensNA":
                    objective.setLensNA(rdouble(float(value)))
                elif key == "NominalMagnification":
                    objective.setNominalMagnification(rdouble(float(value)))
                elif key == "CalibratedMagnification":
                    objective.setCalibratedMagnification(rdouble(float(value)))
                elif key == "Immersion":
                    # weirdly this seems to be the most elegant/quick way to get the type object from the enums
                    immersion = query_service.findByQuery("from Immersion as i where lower(i.value) like lower('%s')" % value, None)
                    objective.setImmersion(immersion)
                elif key == "Correction":
                    # weirdly this seems to be the most elegant/quick way to get the type object from the enums
                    correction = query_service.findByQuery("from Correction as c where lower(c.value) like lower('%s')" % value, None)
                    objective.setCorrection(correction)
                elif key == "WorkingDistance":
                    wd = LengthI()
                    wd.setValue(float(value))
                    wd.setUnit(UnitsLength.MICROMETER)
                    # debug
                    print("WorkingDistance_Length:  ", wd)
                    objective.setWorkingDistance(wd)
                elif key == "Iris":
                    objective.setIris(wrap(value))

        # check if it exists and keep existing values
        # but fill empty attributes
        elif not overwrite and objective:
            for key, value in merged_metadata.get("Objective", {}).items():
                if key == "Manufacturer" and existing_metadata["Manufacturer"] is None:
                    objective.setManufacturer(wrap(value))
                elif key == "Model" and existing_metadata["Model"] is None:
                    objective.setModel(wrap(value))
                elif key == "Version" and existing_metadata["Version"] is None:
                    objective.setVersion(rint(int(value)))
                elif key == "LotNumber" and existing_metadata["LotNumber"] is None:
                    objective.setLotNumber(wrap(value))
                elif key == "SerialNumber" and existing_metadata["SerialNumber"] is None:
                    objective.setSerialNumber(wrap(value))
                elif key == "LensNA" and existing_metadata["LensNA"] is None:
                    objective.setLensNA(rdouble(float(value)))
                elif key == "NominalMagnification" and existing_metadata["NominalMagnification"] is None:
                    objective.setNominalMagnification(rdouble(float(value)))
                elif key == "CalibratedMagnification" and existing_metadata["CalibratedMagnification"] is None:
                    objective.setCalibratedMagnification(rdouble(float(value)))
                elif key == "Immersion" and existing_metadata["Immersion"] is None:
                    # weirdly this seems to be the most elegant/quick way to get the type object from the enums
                    immersion = query_service.findByQuery("from Immersion as i where lower(i.value) like lower('%s')" % value, None)
                    objective.setImmersion(immersion)
                elif key == "Correction" and existing_metadata["Correction"] is None:
                    # weirdly this seems to be the most elegant/quick way to get the type object from the enums
                    correction = query_service.findByQuery("from Correction as c where lower(c.value) like lower('%s')" % value, None)
                    objective.setCorrection(correction)
                elif key == "WorkingDistance" and existing_metadata["WorkingDistance"] is None:
                    wd = LengthI()
                    wd.setValue(float(value))
                    wd.setUnit(UnitsLength.MICROMETER)
                    objective.setWorkingDistance(wd)
                elif key == "Iris" and existing_metadata["Iris"] is None:
                    objective.setIris(wrap(value))

        if objectives_exist:
            # replace the first objective of the array with the new one
            objectives[0] = objective
        else:
            objectives = [objective]        
        instrument.addAllObjectiveSet(objectives)
        # save the modified instrument
        instrument = update_service.saveAndReturnObject(instrument)

        # select the objective for the image
        objective_setting = ObjectiveSettingsI()
        objective_setting.setObjective(objective)
        image_obj = image._obj
        image_obj.setObjectiveSettings(objective_setting)
        # check if the image_obj is needed back?!?!
        image_obj = update_service.saveAndReturnObject(image_obj)

        # FilterSet

        # Filter

        # Dichroic

        ############
        # Channels #
        ############

        # we need the logicalChannel object to actually
        # set the attributes
        channels = image.getChannels(noRE=True)
        for i, channel in enumerate(channels):
            logical_channel = channel._obj.getLogicalChannel()
            existing_metadata = {}
            existing_metadata = get_existing_logicalChannel_metadata(logical_channel)
            # we assume that there has to be a logical channel for each channel
            # simply overwrite everything
            if overwrite :
                ch = merged_metadata["Channel"][i]
                for key, value in ch.items():
                    if key == "Name":
                        logical_channel.setName(wrap(value))
                    elif key == "PinHoleSize":
                        pin_hole_size = LengthI()
                        pin_hole_size.value = float(value)
                        pin_hole_size.unit = UnitsLength.MICROMETER
                        logical_channel.setPinHoleSize(pin_hole_size)
                    elif key == "Illumination":
                        illumination = query_service.findByQuery("from Illumination as i where lower(i.value) like lower('%s')" % value, None)
                        logical_channel.setContrastMethod(illumination)
                    elif key == "ContrastMethod":
                        contrast_method = query_service.findByQuery("from ContrastMethod as c where lower(c.value) like lower('%s')" % value, None)
                        logical_channel.setContrastMethod(contrast_method)
                    elif key == "ExcitationWavelength":
                        excitation_wavelength = LengthI()
                        excitation_wavelength.value = float(value)
                        excitation_wavelength.unit = UnitsLength.NANOMETER
                        logical_channel.setExcitationWave(excitation_wavelength)
                    elif key == "EmissionWavelength":
                        emission_wavelength = LengthI()
                        emission_wavelength.value = float(value)
                        emission_wavelength.unit = UnitsLength.NANOMETER
                        logical_channel.setEmissionWave(emission_wavelength)
                    elif key == "Fluor":
                        logical_channel.setFluor(wrap(value))
                    elif key == "NDFilter":
                        logical_channel.setNdFilter(rdouble(float(value)))
                    elif key == "SamplesPerPixel":
                        logical_channel.setSamplesPerPixel(rint(int(value)))
                    elif key == "AcquisitionMode":
                        acquisition_mode = query_service.findByQuery("from AcquisitionMode as a where lower(a.value) like lower('%s')" % value, None)
                        logical_channel.setAcquisitionMode(acquisition_mode)
                    elif key == "PockelCellSetting":
                        logical_channel.setPockelCellSetting(rint(int(value)))
                    # link the correct detector to the channel
                    elif key == "Detector":
                        # for now just simply select the first (modified above) detector for all channels
                        detectors = instrument.copyDetector()
                        detector = detectors[0]
                        detector_settings = DetectorSettingsI()
                        detector_settings.setDetector(detector)
                        logical_channel.setDetectorSettings(detector_settings)
                    elif key == "LightPath":
                        # not sure how to link this properly yet
                        pass
                    elif key == "PhotometricInterpretation":
                        # not sure how to link this properly yet
                        pass
                        pass
                    elif key == "LightSourceSettings":
                        # not sure how to link this properly yet
                        pass
                    elif key == "FilterSet":
                        # not sure how to link this properly yet
                        pass
                    elif key == "OTF":
                        # not sure how to link this properly yet
                        pass
                
            # check if it exists and keep existing values
            # but fill empty attributes
            elif not overwrite:
                ch = merged_metadata["Channel"][i]
                for key, value in ch.items():
                    if key == "Name" and existing_metadata["Name"] is None:
                        logical_channel.setName(wrap(value))
                    elif key == "PinHoleSize" and existing_metadata["PinHoleSize"] is None:
                        pin_hole_size = LengthI()
                        pin_hole_size.value = float(value)
                        pin_hole_size.unit = UnitsLength.MICROMETER
                        logical_channel.setPinHoleSize(pin_hole_size)
                    elif key == "Illumination" and existing_metadata["Illumination"] is None:
                        illumination = query_service.findByQuery("from Illumination as i where lower(i.value) like lower('%s')" % value, None)
                        logical_channel.setContrastMethod(illumination)
                    elif key == "ContrastMethod" and existing_metadata["ContrastMethod"] is None:
                        contrast_method = query_service.findByQuery("from ContrastMethod as c where lower(c.value) like lower('%s')" % value, None)
                        logical_channel.setContrastMethod(contrast_method)
                    elif key == "ExcitationWavelength" and existing_metadata["ExcitationWavelength"] is None:
                        excitation_wavelength = LengthI()
                        excitation_wavelength.value = float(value)
                        excitation_wavelength.unit = UnitsLength.NANOMETER
                        logical_channel.setExcitationWave(excitation_wavelength)
                    elif key == "EmissionWavelength" and existing_metadata["EmissionWavelength"] is None:
                        emission_wavelength = LengthI()
                        emission_wavelength.value = float(value)
                        emission_wavelength.unit = UnitsLength.NANOMETER
                        logical_channel.setEmissionWave(emission_wavelength)
                    elif key == "Fluor" and existing_metadata["Fluor"] is None:
                        logical_channel.setFluor(wrap(value))
                    elif key == "NDFilter" and existing_metadata["NDFilter"] is None:
                        logical_channel.setNdFilter(rdouble(float(value)))
                    elif key == "SamplesPerPixel" and existing_metadata["SamplesPerPixel"] is None:
                        logical_channel.setSamplesPerPixel(rint(int(value)))
                    elif key == "AcquisitionMode" and existing_metadata["AcquisitionMode"] is None:
                        acquisition_mode = query_service.findByQuery("from AcquisitionMode as a where lower(a.value) like lower('%s')" % value, None)
                        logical_channel.setAcquisitionMode(acquisition_mode)
                    elif key == "PockelCellSetting" and existing_metadata["PockelCellSetting"] is None:
                        logical_channel.setPockelCellSetting(rint(int(value)))
                    # link the correct detector to the channel
                    elif key == "Detector" and existing_metadata["Detector"] is None:
                        # for now just simply select the first (modified above) detector for all channels
                        detectors = instrument.copyDetector()
                        detector = detectors[0]
                        detector_settings = DetectorSettingsI()
                        detector_settings.setDetector(detector)
                        logical_channel.setDetectorSettings(detector_settings)
                    elif key == "LightPath":
                        # not sure how to link this properly yet
                        pass
                    elif key == "PhotometricInterpretation":
                        # not sure how to link this properly yet
                        pass
                        pass
                    elif key == "LightSourceSettings":
                        # not sure how to link this properly yet
                        pass
                    elif key == "FilterSet":
                        # not sure how to link this properly yet
                        pass
                    elif key == "OTF":
                        # not sure how to link this properly yet
                        pass

            # save the changes to the logical channel
            update_service.saveObject(logical_channel)

        #--------
        #|Planes|
        #--------

        # access PlaneInfo to set ExposureTime
        # hydrate the PlaneInfoSeq with a query for Pixels
        query_service = conn.getQueryService()
        params = omero.sys.ParametersI()
        params.addId(image_id)
        # this would enable the Query across groups
        # but should not be necessary for the script
        #conn.SERVICE_OPTS.setOmeroGroup(-1)
        query = f"SELECT p FROM Image i JOIN i.pixels p JOIN FETCH p.planeInfo pi WHERE i.id = :id"
        pixels= query_service.findAllByQuery(query, params)        
        # query returns empty list if no PlaneInfo exists

        # then we have to create new PlaneInfo objects for each channel
        # and link them to the Pixels
        if len(pixels) == 0:
            pixels = image.getPrimaryPixels()._obj
            for i, channel in enumerate(merged_metadata.get("Channel", [])):
                # create new PlaneInfo for each channel and set ExposureTime
                plane_info = omero.model.PlaneInfoI()
                time_span = channel.get("ExposureTime", {}).get("value", None)
                time_unit = find_time_unit(channel.get("ExposureTime", {}).get("unit", None))
                exposure_time = omero.model.TimeI(time_span, time_unit)
                plane_info.setExposureTime(exposure_time)
                # save each new PlaneInfo object and link it to the Pixels
                plane_info = update_service.saveObjectandReturn(plane_info)
                pixels.addPlaneInfo(plane_info)
            # save the Pixels with the new PlaneInfo objects
            update_service.saveObject(pixels)

        # if PlaneInfo exist we will loop through them and match them with 
        # Channel metadata according to their order
        elif len(pixels) > 0:
            plane_infos = pixels[0].copyPlaneInfo()
            for i, plane_info in enumerate(plane_infos):
                time_span = merged_metadata.get("Channel", {})[i].get("ExposureTime", {}).get("value", None)
                time_unit = find_time_unit(merged_metadata.get("Channel", {})[i].get("ExposureTime", {}).get("unit", None))
                exposure_time = omero.model.TimeI(time_span, time_unit)
                plane_info.setExposureTime(exposure_time)
                # remove deltaT per special request
                plane_info.setDeltaT(None)
                # or maybe
                #plane_info.setDeltaT(omero.model.TimeI(rfloat(0), UnitsTime.MICROSECOND))
                #update_service.saveObject(plane_info)
            pixels[0].addAllPlaneInfoSet(plane_infos)
            # save the Pixels object rather than the PlaneInfo objects
            update_service.saveObject(pixels[0])
        # for the unlikely but possible event that more than one Pixels objects are linked to the image
        else:
            print(f"Something went wrong with image '{image_id}', "
                  "there are more than one Pixels objects linked to the image.")
    # compose return message
    message = "DONE"
    return message

def get_image_ids(conn, script_params):
    """
    Returns a list of image IDs based on the user input of the data type and corresponding IDs.
    Returns:
        image_ids: A list of image IDs.
    """
    image_ids = []
    if script_params["Data_Type"] == "Image":
        image_ids = script_params["IDs"]
    elif script_params["Data_Type"] == "Dataset":
        dataset_ids = script_params["IDs"]
        for dataset_id in dataset_ids:
            dataset = conn.getObject("Dataset", dataset_id)
            for image in dataset.listChildren():
                image_ids.append(image.getId())
    elif script_params["Data_Type"] == "Project":
        project_ids = script_params["IDs"]
        for project_id in project_ids:
            project = conn.getObject("Project", project_id)
            for dataset in project.listChildren():
                for image in dataset.listChildren():
                    image_ids.append(image.getId())
    return image_ids


def get_existing_microscope_metadata(microscope):
    # under the assumption we deal with MicroscopeI objects
    existing_metadata = {}
    existing_metadata["Manufacturer"] = microscope.manufacturer if microscope.manufacturer else None
    existing_metadata["Model"] = microscope.model if microscope.model else None
    existing_metadata["Type"] = microscope.type if microscope.type else None
    existing_metadata["Version"] = microscope.version if microscope.version else None
    existing_metadata["LotNumber"] = microscope.lotNumber if microscope.lotNumber else None
    existing_metadata["SerialNumber"] = microscope.serialNumber if microscope.serialNumber else None
    return existing_metadata

def get_existing_detector_metadata(detector):
    # under the assumption we deal with DetectorI objects
    existing_metadata = {}
    existing_metadata["Manufacturer"] = detector.manufacturer if detector.manufacturer else None
    existing_metadata["Model"] = detector.model if detector.model else None
    existing_metadata["Type"] = detector.type if detector.type else None
    existing_metadata["Version"] = detector.version if detector.version else None
    existing_metadata["LotNumber"] = detector.lotNumber if detector.lotNumber else None
    existing_metadata["SerialNumber"] = detector.serialNumber if detector.serialNumber else None
    existing_metadata["Voltage"] = detector.voltage if detector.voltage else None
    existing_metadata["Gain"] = detector.gain if detector.gain else None
    existing_metadata["OffsetValue"] = detector.offsetValue if detector.offsetValue else None
    existing_metadata["Zoom"] = detector.zoom if detector.zoom else None
    existing_metadata["AmplificationGain"] = detector.amplificationGain if detector.amplificationGain else None
    return existing_metadata

def get_existing_objective_metadata(objective):
    # under the assumption we deal with ObjectiveI objects
    existing_metadata = {}
    existing_metadata["Manufacturer"] = objective.manufacturer if objective.manufacturer else None
    existing_metadata["Model"] = objective.model if objective.model else None
    existing_metadata["Version"] = objective.version if objective.version else None
    existing_metadata["LotNumber"] = objective.lotNumber if objective.lotNumber else None
    existing_metadata["SerialNumber"] = objective.serialNumber if objective.serialNumber else None
    existing_metadata["LensNA"] = objective.lensNA if objective.lensNA else None
    existing_metadata["NominalMagnification"] = objective.nominalMagnification if objective.nominalMagnification else None
    existing_metadata["CalibratedMagnification"] = objective.calibratedMagnification if objective.calibratedMagnification else None
    existing_metadata["Immersion"] = objective.immersion if objective.immersion else None
    existing_metadata["Correction"] = objective.correction if objective.correction else None
    existing_metadata["WorkingDistance"] = objective.workingDistance if objective.workingDistance else None
    existing_metadata["Iris"] = objective.iris if objective.iris else None
    return existing_metadata

def get_existing_logicalChannel_metadata(logical_channel):
    existing_metadata = {}
    existing_metadata["Name"] = logical_channel.name if logical_channel.name else None
    existing_metadata["PinHoleSize"] = logical_channel.pinHoleSize if logical_channel.pinHoleSize else None
    existing_metadata["Illumination"] = logical_channel.illumination if logical_channel.illumination else None
    existing_metadata["ContrastMethod"] = logical_channel.contrastMethod if logical_channel.contrastMethod else None
    existing_metadata["ExcitationWavelength"] = logical_channel.excitationWave if logical_channel.excitationWave else None
    existing_metadata["EmissionWavelength"] = logical_channel.emissionWave if logical_channel.emissionWave else None
    existing_metadata["Fluor"] = logical_channel.fluor if logical_channel.fluor else None
    existing_metadata["NDFilter"] = logical_channel.ndFilter if logical_channel.ndFilter else None
    existing_metadata["SamplesPerPixel"] = logical_channel.samplesPerPixel if logical_channel.samplesPerPixel else None
    existing_metadata["AcquisitionMode"] = logical_channel.mode if logical_channel.mode else None
    existing_metadata["PockelCellSetting"] = logical_channel.pockelCellSetting if logical_channel.pockelCellSetting else None
    existing_metadata["Detector"] = logical_channel.detectorSettings if logical_channel.detectorSettings else None

def get_original_metadata(image_id, conn):
    """
    Returns the original metadata of the image as a dictionary.
    This corresponds to the 'StructuredAnnotations' of the 
    image.
    
    Returns:
        series_metadata_dict: A dictionary containing the original metadata.
    """
    image = conn.getObject("Image", image_id)
    f, series_metadata, g_m = image.loadOriginalMetadata()
    # convert the list of tuples to a dictionary for easier access
    series_metadata_dict = {key: value for key, value in series_metadata}

    return series_metadata_dict

def find_time_unit(unit_str):
    """
    creates the correct omero.model.enums.UnitsTime from a string
    """
    unit = None
    if unit_str.lower()=="ns":
        unit = UnitsTime.NANOSECOND
    elif unit_str.lower()=="ms":
        unit = UnitsTime.MILLISECOND
    elif unit_str.lower()=="µs" or unit_str.lower()=="us":
        unit = UnitsTime.MICROSECOND
    elif unit_str.lower()=="s":
        unit = UnitsTime.SECOND
    elif unit_str.lower()=="min" or unit_str.lower()=="m":
        unit = UnitsTime.MINUTE
    elif unit_str.lower()=="h":
        unit = UnitsTime.HOUR
    else:
        print("The time unit could not be correctly identified. Please check"
              " your configuration file. Supported time units are:"
              " ns, µs (or us), ms, s, min (or m), h.")

    return unit

def apply_formula(value, formula):
    """
    Supports simple formulas like '/1000000', '*2', '+5', '-3'.
    If conversion fails, returns the original value unchanged.
    """
    if formula is None:
        return value
    if not isinstance(formula, str) or len(formula) < 2:
        return value

    try:
        x = float(value)
        op = formula[0]
        n = float(formula[1:])

        if op == "/":
            return x / n
        if op == "*":
            return x * n
        if op == "+":
            return x + n
        if op == "-":
            return x - n
    except Exception:
        pass

    return value

def match_dynamic_metadata(structured_annotations, config_json):
    """
    Resolve dynamic metadata against structured_annotations.
    - For nodes with "Multiple": true, dynamic fields are resolved as ordered lists.
    - Channel matching is purely by list index (order in structured_annotations).
    - Assumes no missing/skipped channel entries across dynamic fields.

    Returns:
      (resolved_config, missing_keys)
    """
    missing_keys = []

    def _collect_prefixed_values(prefix):
        """
        Return list of values for original keys that start with prefix,
        preserving structured_annotations iteration order.
        """
        if not isinstance(prefix, str):
            return []
        return [v for k, v in structured_annotations.items() if k.startswith(prefix)]

    def _normalize_measurement(spec_resolved):
        """
        {"Name": x, "Formula": "/1000", "Unit": "ms"} -> {"value": y, "unit": "ms"}
        """
        if not (isinstance(spec_resolved, dict) and "Name" in spec_resolved and "Unit" in spec_resolved):
            return spec_resolved

        value = spec_resolved["Name"]
        if "Formula" in spec_resolved:
            value = apply_formula(value, spec_resolved["Formula"])

        normalized = {"value": value, "unit": spec_resolved["Unit"]}
        for k, v in spec_resolved.items():
            if k not in {"Name", "Formula", "Unit"}:
                normalized[k] = v
        return normalized

    def _resolve_multiple_node(node):
        if node.get("Multiple") is not True:
            return None

        resolved_fields = {}
        n_channels = None

        for field, spec in node.items():
            if field == "Multiple":
                continue

            # A) measurement object with Name/Formula/Unit
            if isinstance(spec, dict) and "Name" in spec:
                raw_values = _collect_prefixed_values(spec["Name"])
                if not raw_values:
                    missing_keys.append(spec["Name"])
                    continue

                values = []
                for raw_val in raw_values:
                    value = raw_val
                    if "Formula" in spec:
                        value = apply_formula(value, spec["Formula"])
                    if "Unit" in spec:
                        value = {"value": value, "unit": spec["Unit"]}
                    values.append(value)

                resolved_fields[field] = values
                if n_channels is None:
                    n_channels = len(values)
                else:
                    n_channels = min(n_channels, len(values))
                continue

            # B) direct string prefix (e.g. "Name": "Information|Image|Channel|Name #")
            if isinstance(spec, str):
                values = _collect_prefixed_values(spec)
                if not values:
                    missing_keys.append(spec)
                    continue

                resolved_fields[field] = values
                if n_channels is None:
                    n_channels = len(values)
                else:
                    n_channels = min(n_channels, len(values))
                continue

            # C) constant / nested non-multiple node
            resolved_fields[field] = resolve(spec)

        if n_channels is None:
            return []

        channels = []
        for i in range(n_channels):
            item = {}
            for field, field_value in resolved_fields.items():
                if isinstance(field_value, list):
                    item[field] = field_value[i]
                else:
                    item[field] = field_value
            channels.append(item)

        return channels

    def resolve(node):
        if isinstance(node, dict):
            expanded = _resolve_multiple_node(node)
            if expanded is not None:
                return expanded

            resolved = {k: resolve(v) for k, v in node.items()}
            return _normalize_measurement(resolved)

        if isinstance(node, list):
            return [resolve(x) for x in node]

        if isinstance(node, str):
            if node in structured_annotations:
                return structured_annotations[node]
            if "|" in node:
                missing_keys.append(node)
            return node

        return node

    resolved_config = resolve(config_json)
    return resolved_config, sorted(set(missing_keys))


def merge_static_dynamic_metadata(static_metadata, resolved_dynamic_metadata):
    """
    Deep-merge static + resolved dynamic metadata.

    Special case:
    - If static is a dict and dynamic is a list of dicts (e.g. Channel),
      static dict is merged into every list item.

    Returns: (merged_metadata, conflicts)
    """
    conflicts = []

    def _merge_static_dict_into_dynamic_list(static_dict, dynamic_list, path):
        merged_list = []
        for i, item in enumerate(dynamic_list):
            item_path = f"{path}[{i}]"
            if isinstance(item, dict):
                merged_list.append(merge(static_dict, item, item_path))
            else:
                conflicts.append(item_path)
                raise ValueError(
                    f"Metadata conflict at '{item_path}': "
                    f"expected dict item in dynamic list, got {type(item).__name__}"
                )
        return merged_list

    def merge(static_node, dynamic_node, path=""):
        # dict + dict -> recursive merge
        if isinstance(static_node, dict) and isinstance(dynamic_node, dict):
            merged = copy.deepcopy(static_node)
            for key, d_val in dynamic_node.items():
                next_path = f"{path}.{key}" if path else key

                if key not in merged:
                    merged[key] = copy.deepcopy(d_val)
                    continue

                s_val = merged[key]

                if isinstance(s_val, dict) and isinstance(d_val, dict):
                    merged[key] = merge(s_val, d_val, next_path)

                # Special case: static dict + dynamic list (Channel pattern)
                elif isinstance(s_val, dict) and isinstance(d_val, list):
                    merged[key] = _merge_static_dict_into_dynamic_list(s_val, d_val, next_path)

                else:
                    conflicts.append(next_path)
                    raise ValueError(
                        f"Metadata conflict at '{next_path}': "
                        f"static={s_val!r}, dynamic={d_val!r}"
                    )

            return merged

        # Root-level special case too
        if isinstance(static_node, dict) and isinstance(dynamic_node, list):
            return _merge_static_dict_into_dynamic_list(static_node, dynamic_node, path or "<root>")

        # non-dict mismatch
        if static_node != dynamic_node:
            conflicts.append(path or "<root>")
            raise ValueError(
                f"Metadata conflict at '{path or '<root>'}': "
                f"static={static_node!r}, dynamic={dynamic_node!r}"
            )

        return copy.deepcopy(static_node)

    merged_metadata = merge(static_metadata or {}, resolved_dynamic_metadata or {})
    return merged_metadata, conflicts

def run_script():
    """
    The main entry point of the script, as called by the client via the
    scripting service, passing the required parameters.
    """

    # get the correct config
    with open(CONFIG_PATH) as f:
        config_json = json.load(f)

    data_types = [rstring('Project'),rstring('Dataset'), rstring('Image')]
    config_options = list(config_json.keys())

    client = scripts.client(
        'Add_technical_metadata.py',
        """This script will add technical metadata to images according to a"
        " custom configuration.\n It will either overwrite existing technical"
        " metadata or only fill empty attributes, depending on the user choice.""",

        scripts.String(
            "Data_Type", optional=False, grouping="1",
            description="Choose source of images",
            values=data_types, default="Dataset"),

        scripts.List(
            "IDs", optional=False, grouping="2",
            description="List of IDs"
            " Plates.").ofType(rlong(0)),

        scripts.String(
            "Specification", grouping="3", values=config_options, optional=False,
            description="Select a configuration for the technical metadata to be added."),

        scripts.Bool(
            "Overwrite_existing_technical_metadata", grouping="4", optional=False, default=False,
            description="Check if you want to overwrite existing technical metadata."),

        version="1",
        authors=["Jens Wendt"],
        institutions=["University of Münster"],
        contact="jens.wendt@uni-muenster.de",
    )

    try:
        # get the script parameters 
        script_params = client.getInputs(unwrap=True)

        # wrap client to use the Blitz Gateway
        conn = BlitzGateway(client_obj=client)

        # get the correct microscope from the config
        microscope =  config_json[script_params["Specification"]]

        # call the main function to add technical metadata to the images
        message = set_new_metadata(conn, script_params, microscope)

        client.setOutput("Message", rstring(message))
        # if new_obj:
        #     client.setOutput("New_Object", robject(new_obj))

    finally:
        client.closeSession()


if __name__ == "__main__":
    run_script()

# ToDos:
# - check if I can remove the "Series Metadata" section from the original metadata GUI
# - why is there a duplicate line "Serial number" for Microscope in the GUI???
# - Filterset for Channel
# - proper matching logic for detectors and channels
# - refactor match_dynamic_metadata to just print keys it didnt find, omit the missing_keys return
# - check logic for unnecessary savings of objects
# - use lambda for get_existing_XXX_metadata functions
# - check how to order of detectors/objectives/etc. is determined while GETTING and SETTING