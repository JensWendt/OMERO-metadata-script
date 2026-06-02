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
# @version 0.2.2

from curses import version
import json
import copy
import re

import omero.scripts as scripts
from omero.gateway import BlitzGateway
import omero

# special imports
from omero.rtypes import rint, rlong, rstring, rfloat, rdouble, wrap
from omero.model import InstrumentI, MicroscopeI, ObjectiveI, TransmittanceRangeI, ObjectiveSettingsI \
    , LengthI, DetectorI, DetectorSettingsI, FilterI, FilterSetI, LightPathI, TimeI, ElectricPotentialI \
    , FrequencyI, FilterSetExcitationFilterLinkI, FilterSetEmissionFilterLinkI
from omero.model.enums import UnitsLength, UnitsTime, UnitsElectricPotential, UnitsFrequency


# get the config file and parse it as json
CONFIG_PATH = "/opt/omero/metadata_script_config.json"

MICROSCOPE_ATTRS = {
    "Manufacturer": "manufacturer",
    "Model": "model",
    "Type": "type",
    "Version": "version",
    "LotNumber": "lotNumber",
    "SerialNumber": "serialNumber",
}

DETECTOR_ATTRS = {
    "Manufacturer": "manufacturer",
    "Model": "model",
    "Type": "type",
    "Version": "version",
    "LotNumber": "lotNumber",
    "SerialNumber": "serialNumber",
    "Voltage": "voltage",
    "Gain": "gain",
    "OffsetValue": "offsetValue",
    "Zoom": "zoom",
    "AmplificationGain": "amplificationGain",
}

OBJECTIVE_ATTRS = {
    "Manufacturer": "manufacturer",
    "Model": "model",
    "Version": "version",
    "LotNumber": "lotNumber",
    "SerialNumber": "serialNumber",
    "LensNA": "lensNA",
    "NominalMagnification": "nominalMagnification",
    "CalibratedMagnification": "calibratedMagnification",
    "Immersion": "immersion",
    "Correction": "correction",
    "WorkingDistance": "workingDistance",
    "Iris": "iris",
}

LOGICAL_CHANNEL_ATTRS = {
    "Name": "name",
    "PinHoleSize": "pinHoleSize",
    "Illumination": "illumination",
    "ContrastMethod": "contrastMethod",
    "ExcitationWavelength": "excitationWave",
    "EmissionWavelength": "emissionWave",
    "Fluor": "fluor",
    "NDFilter": "ndFilter",
    "SamplesPerPixel": "samplesPerPixel",
    "AcquisitionMode": "mode",
    "PockelCellSetting": "pockelCellSetting",
    "Detector": "detectorSettings",
}

PLANE_INFO_ATTRS = {
    "TheZ": "theZ",
    "TheC": "theC",
    "TheT": "theT",
    "DeltaT": "deltaT",
    "PositionX": "positionX",
    "PositionY": "positionY",
    "PositionZ": "positionZ",
    "ExposureTime": "exposureTime"
}

FILTER_ATTRS = {
    "Manufacturer": "manufacturer",
    "Model": "model",
    "LotNumber": "lotNumber",
    "SerialNumber": "serialNumber",
    "FilterWheel": "filterWheel",
    "Type": "type",
    "TransmittanceRange": "transmittanceRange"
}

FILTER_SET_ATTRS = {
    "Manufacturer": "manufacturer",
    "Model": "model",
    "LotNumber": "lotNumber",
    "SerialNumber": "serialNumber",
    "ExcitationFilter": "excitationFilterLinkSeq",
    "EmissionFilter": "emissionFilterLinkSeq",
    "Dichroic": "dichroic"
}

IMAGE_ATTRS = {
    "AcquisitionDate": "acquisitionDate",
    "Objective": "objectiveSettings",
    "Name": "name",
    "Description": "description"
}

MULTIPLE_LIST_NODES = {"Objective", "Detector", "Filter", "FilterSet", "Channel"}
DELETE_MARKER = "DELETE"

MICROSCOPE_ENUM_KEYS = {"Type": "MicroscopeType",}

DETECTOR_ENUM_KEYS = {"Type": "DetectorType",}

OBJECTIVE_ENUM_KEYS = {"Immersion": "Immersion","Correction": "Correction",}

FILTER_ENUM_KEYS = {"Type": "FilterType",}

LOGICAL_CHANNEL_ENUM_KEYS = {"Illumination": "Illumination",
    "ContrastMethod": "ContrastMethod",
    "AcquisitionMode": "AcquisitionMode",}

#################
# Main function #
#################

def set_new_metadata(conn, script_params, config):

    # get the services
    update_service = conn.getUpdateService()
    types_service = conn.getTypesService()
    query_service = conn.getQueryService()
    overwrite = script_params["Overwrite_existing_technical_metadata"]

    # get Image IDs
    image_ids = get_image_ids(conn, script_params)

#############
# Main Loop #
#############
    image_counter = 0
    total_metadata_added = 0
    for image_id in image_ids:

        metadata_added = 0

        # get original metadata of the image
        structured_annotations = get_original_metadata(image_id, conn)

        # resolve dynamic section
        resolved_dynamic, missing_dynamic = match_dynamic_metadata(structured_annotations,config.get("Dynamic", {}))

        # merge with static section (static values win over dynamic values)
        merged_metadata, conflicts = merge_static_dynamic_metadata(config.get("Static", {}), resolved_dynamic)
        merged_metadata = resolve_cross_references(merged_metadata)

        #start with the instrument which links all together
        image = conn.getObject("Image", image_id)

        # debug
        print(f"processing image '{image.getName()}', id {image_id}")
        print(f"  merged metadata for image '{image.getName()}', id {image_id}:\n"
              , json.dumps(merged_metadata, indent=2, default=str))

        # get the InstrumentI object
        instrument = image.getInstrument()._obj if image.getInstrument() else None
        # if no instrument exists, create a new one
        if not instrument:
            instrument = InstrumentI()
            image._obj.setInstrument(instrument)
            # save the image and get it new
            update_service.saveObject(image._obj)
            image = conn.getObject("Image", image_id)
            instrument = image.getInstrument()._obj
            print(f"  no instrument object linked to image, created new one 'id:{instrument.getId()._val}'")

        # get the hydrated instrument with linked Microscope, Detectors, Objectives, Filters and FilterSets

        ##############
        # Microscope #
        ##############

        # check if we need to touch the Microscope at all
        if "Microscope" in merged_metadata:
            existing_metadata = {}
            microscope = instrument.getMicroscope()
            if microscope:
                existing_metadata = _get_attribute_presence(microscope, MICROSCOPE_ATTRS)
            if not microscope:
                # create a new Microscope and link it to the instrument, 
                # so we have a place to put the microscope metadata from the config
                microscope = MicroscopeI()
                microscope.setType(types_service.getEnumeration("MicroscopeType", "Unknown"))
                print("  no microscope object linked to instrument, created new one")
                existing_metadata = _empty_attribute_presence(MICROSCOPE_ATTRS)
            
            for key, value in merged_metadata.get("Microscope", {}).items():
                if not _should_update(
                    overwrite,
                    existing_metadata,
                    key,
                    value=value,
                    obj=microscope,
                    attr_map=MICROSCOPE_ATTRS,
                    types_service=types_service,
                    enum_key_map=MICROSCOPE_ENUM_KEYS
                ):
                    continue
                if key == "Manufacturer":
                    microscope.setManufacturer(wrap(value))
                    metadata_added+=1
                elif key == "Model":
                    microscope.setModel(wrap(value))
                    metadata_added+=1
                elif key == "Type":
                    mtype = types_service.getEnumeration("MicroscopeType", value)
                    microscope.setType(mtype)
                    metadata_added+=1
                elif key == "Version":
                    microscope.setVersion(rint(int(value)))
                    metadata_added+=1
                elif key == "LotNumber":
                    microscope.setLotNumber(wrap(value))
                    metadata_added+=1
                elif key == "SerialNumber":
                    microscope.setSerialNumber(wrap(value))
                    metadata_added+=1
                else:
                    print(f"There is no attribute '{key}' for Microscope in the OME model."
                        " Please check your configuration file and the OME data model documentation.")
            # save the (changed) microscope
            microscope = update_service.saveAndReturnObject(microscope)
            # reload a fresh instrument before linking to reduce optimistic lock risk
            fresh_image = conn.getObject("Image", image_id)
            fresh_instrument = fresh_image.getInstrument()._obj if fresh_image.getInstrument() else instrument
            if fresh_instrument is not None:
                instrument = fresh_instrument
            # link it to the instrument
            instrument.setMicroscope(microscope)
            # save the modified instrument
            instrument = update_service.saveAndReturnObject(instrument)
            # debug
            print(f"  updated microscope with id {microscope.getId()._val} and instrument with id {instrument.getId()._val}")

        ##############
        # Detectors  #
        ##############

        # check if we need to touch Detectors at all
        if "Detector" in merged_metadata:
            detector_configs = _get_multiple_config_nodes(merged_metadata, "Detector")
            # get detectors --> order is random
            detectors = _copy_instrument_children_safe(instrument, "Detector", query_service)
            matched_detectors = {}

            if detectors:
                matched_detectors = match_detectors_to_config(detectors, detector_configs)
                if len(detector_configs) > len(detectors):
                    print(f"  Warning: There are more detectors in the config than linked to the instrument of image '{image.getName()}'. "
                          "The script will try to match the existing detectors to the config detectors by their attributes, "
                          "and create new detectors for the unmatched config detectors.")
                    # create new detectors and match them to the yet unmatched config detectors
                    for i in range(len(detector_configs) - len(detectors)):
                        new_detector = DetectorI()
                        new_detector.setInstrument(instrument)
                        new_detector.setType(types_service.getEnumeration("DetectorType", "Unknown"))
                        print("  created new detector")
                        new_detector = update_service.saveAndReturnObject(new_detector)
                        # find the first unmatched config detector and link it to the new detector
                        for config_detector in detector_configs:
                            if config_detector["Id"] not in matched_detectors:
                                matched_detectors[config_detector["Id"]] = new_detector.getId()._val
                                print(f"  Matched unmatched config detector {config_detector['Id']} to newly created detector {new_detector.getId()._val}.")
                                break
                        detectors.append(new_detector)
                elif len(detectors) > len(detector_configs):
                    print(f"  Warning: There are more detectors linked to the instrument of image '{image.getName()}' than defined in the config."
                          "Detectors that cannot be matched will be ignored.")
                # if no detectors could be matched, we bite the bullet and create new ones from scratch
                if len(matched_detectors) == 0:
                    for i in range(len(detector_configs)):
                        new_detector = DetectorI()
                        new_detector.setInstrument(instrument)
                        new_detector.setType(types_service.getEnumeration("DetectorType", "Unknown"))
                        new_detector = update_service.saveAndReturnObject(new_detector)
                        config_id = str(detector_configs[i].get("Id", i))
                        matched_detectors[config_id] = new_detector.getId()._val
                        detectors.append(new_detector)
                        print(f"  Warning: created new detector '{new_detector.getId()._val}' to match with the config.")
                
            else:
                # create new Detectors according to config
                detectors = []
                # create new Detector(s)
                for i in range(len(detector_configs)):
                    new_detector = DetectorI()
                    new_detector.setInstrument(instrument)
                    new_detector.setType(types_service.getEnumeration("DetectorType", "Unknown"))
                    new_detector = update_service.saveAndReturnObject(new_detector)
                    config_id = str(detector_configs[i].get("Id", i))
                    matched_detectors[config_id] = new_detector.getId()._val
                    detectors.append(new_detector)
                print(f"  no detector object linked to instrument, created {len(detectors)} new one(s)")

            # loop through all detectors
            for detector in detectors:
                existing_metadata = _get_attribute_presence(detector, DETECTOR_ATTRS)
                # get matching config detector, with detector.getId()._val
                config_detector_id = next((k for k, v in matched_detectors.items() if v == detector.getId()._val), None)
                # find the detector node where the "Id" attribute is the same as the config_detector_id
                config_detector = next(
                    (d for d in detector_configs if str(d.get("Id")) == str(config_detector_id)), None)
                if config_detector is None:
                    print(f"  Warning: Could not find matching detector config for detector {detector.getId()._val}. Skipping.")
                    continue
                # loop through detectors in the config
                for key, value in config_detector.items():
                    if not _should_update(
                        overwrite,
                        existing_metadata,
                        key,
                        value=value,
                        obj=detector,
                        attr_map=DETECTOR_ATTRS,
                        types_service=types_service,
                        enum_key_map=DETECTOR_ENUM_KEYS
                    ):
                        continue
                    if key == "Manufacturer":
                        detector.setManufacturer(wrap(value))
                        metadata_added+=1
                    elif key == "Model":
                        detector.setModel(wrap(value))
                        metadata_added+=1
                    elif key == "Type":
                        dtype = types_service.getEnumeration("DetectorType", value)
                        detector.setType(dtype)
                        metadata_added+=1
                    elif key == "Version":
                        detector.setVersion(rint(int(value)))
                        metadata_added+=1
                    elif key == "LotNumber":
                        detector.setLotNumber(wrap(value))
                        metadata_added+=1
                    elif key == "SerialNumber":
                        detector.setSerialNumber(wrap(value))
                        metadata_added+=1
                    elif key == "Voltage":
                        voltage = ElectricPotentialI()
                        voltage.setValue(float(value))
                        voltage.setUnit(UnitsElectricPotential.VOLT)
                        detector.setVoltage(voltage)
                        metadata_added+=1
                    elif key == "Gain":
                        detector.setGain(rdouble(float(value)))
                        metadata_added+=1
                    elif key == "OffsetValue":
                        detector.setOffsetValue(rdouble(float(value)))
                        detector.setZoom(rdouble(float(value)))
                        metadata_added+=1
                    elif key == "Zoom":
                        detector.setZoom(rdouble(float(value)))
                        metadata_added+=1
                    elif key == "AmplificationGain":
                        detector.setAmplificationGain(rdouble(float(value)))
                        metadata_added+=1
                # save the (possible) changes
                update_service.saveObject(detector)

        # Persist detector links by saving children directly (safe for unloaded collections).
        if "Detector" in merged_metadata:
            instrument = _link_instrument_children_safe(conn, image_id, instrument, detectors, "Detector", update_service)

        ##############
        # Objectives #
        ##############

        # check if we need to touch Objectives at all
        if "Objective" in merged_metadata:
            objective_configs = _get_multiple_config_nodes(merged_metadata, "Objective")
            # get objectives --> order changes
            objectives = _copy_instrument_children_safe(instrument, "Objective", query_service)
            matched_objectives = {}

            if objectives:
                matched_objectives = match_objectives_to_config(objectives, objective_configs)
                if len(objective_configs) > len(objectives):
                    print(f"  Warning: There are more objectives in the config than linked to the instrument of image '{image.getName()}'. "
                          "The script will try to match the existing objectives to the config objectives by their attributes, "
                          "and create new objectives for the unmatched config objectives.")
                    # create new objectives and match them to the yet unmatched config objectives
                    for _ in range(len(objective_configs) - len(objectives)):
                        new_objective = ObjectiveI()
                        new_objective.setInstrument(instrument)
                        new_objective.setCorrection(types_service.getEnumeration("Correction", "Unknown"))
                        new_objective.setImmersion(types_service.getEnumeration("Immersion", "Unknown"))
                        new_objective = update_service.saveAndReturnObject(new_objective)
                        # find the first unmatched config objective and link it to the new objective
                        for i, config_objective in enumerate(objective_configs):
                            config_id = str(config_objective.get("Id", i))
                            if config_id not in matched_objectives:
                                matched_objectives[config_id] = new_objective.getId()._val
                                print(f"  Matched unmatched config objective {config_id} to newly created objective {new_objective.getId()._val}.")
                                break
                        objectives.append(new_objective)
                if len(objectives) > len(objective_configs):
                    print(f"  Warning: There are more objectives linked to the instrument of image '{image.getName()}' than defined in the config."
                          "Objectives that cannot be matched will be ignored.")
            else:
                # create new Objectives according to config
                objectives = []
                # create new Objective(s)
                for i, config_objective in enumerate(objective_configs):
                    new_objective = ObjectiveI()
                    new_objective.setInstrument(instrument)
                    new_objective.setCorrection(types_service.getEnumeration("Correction", "Unknown"))
                    new_objective.setImmersion(types_service.getEnumeration("Immersion", "Unknown"))
                    new_objective = update_service.saveAndReturnObject(new_objective)
                    config_id = str(config_objective.get("Id", i))
                    matched_objectives[config_id] = new_objective.getId()._val
                    objectives.append(new_objective)
                print(f"  no objective object linked to instrument, created {len(objectives)} new one(s)")
            
            # loop through all objectives
            for objective in objectives:
                existing_metadata = _get_attribute_presence(objective, OBJECTIVE_ATTRS)
                # get matching config objective, with objective.getId()._val
                config_objective_id = next((k for k, v in matched_objectives.items() if v == objective.getId()._val), None)
                # find the objective node where the "Id" attribute is the same as the config_objective_id
                config_objective = next(
                    (o for i, o in enumerate(objective_configs)
                     if str(o.get("Id", i)) == str(config_objective_id)), None)
                if config_objective is None:
                    print(f"  Warning: Could not find matching objective config for objective {objective.getId()._val}. Skipping.")
                    continue

                # loop through objectives in the config
                for key, value in config_objective.items():
                    if not _should_update(
                        overwrite,
                        existing_metadata,
                        key,
                        value=value,
                        obj=objective,
                        attr_map=OBJECTIVE_ATTRS,
                        types_service=types_service,
                        enum_key_map=OBJECTIVE_ENUM_KEYS
                    ):
                        continue
                    if key == "Manufacturer" :
                        objective.setManufacturer(wrap(value))
                        metadata_added+=1
                    elif key == "Model":
                        objective.setModel(wrap(value))
                        metadata_added+=1
                    elif key == "Version":
                        objective.setVersion(rint(int(value)))
                        metadata_added+=1
                    elif key == "LotNumber":
                        objective.setLotNumber(wrap(value))
                        metadata_added+=1
                    elif key == "SerialNumber":
                        objective.setSerialNumber(wrap(value))
                        metadata_added+=1
                    elif key == "LensNA":
                        objective.setLensNA(rdouble(float(value)))
                        metadata_added+=1
                    elif key == "NominalMagnification":
                        objective.setNominalMagnification(rdouble(float(value)))
                        metadata_added+=1
                    elif key == "CalibratedMagnification":
                        objective.setCalibratedMagnification(rdouble(float(value)))
                        metadata_added+=1
                    elif key == "Immersion":
                        immersion = types_service.getEnumeration("Immersion", value)
                        objective.setImmersion(immersion)
                        metadata_added+=1
                    elif key == "Correction":
                        correction = types_service.getEnumeration("Correction", value)
                        objective.setCorrection(correction)
                        metadata_added+=1
                    elif key == "WorkingDistance":
                        wd = LengthI()
                        length_value = float(value["Value"]) if "Value" in value else 0.0
                        wd.setValue(length_value)
                        unit = find_length_unit(value["Unit"]) if "Unit" in value else UnitsLength.MICROMETER
                        wd.setUnit(unit)
                        objective.setWorkingDistance(wd)
                        metadata_added+=1
                    elif key == "Iris":
                        objective.setIris(wrap(value))
                        metadata_added+=1

                # do i need to save here?
                update_service.saveObject(objective)
            
            # Persist objective links by saving children directly.
            instrument = _link_instrument_children_safe(conn, image_id, instrument, objectives, "Objective", update_service)

            # select the objective for the image
            # objective_setting = ObjectiveSettingsI()
            # objective_setting.setObjective(objective)
            # image_obj = image._obj
            # image_obj.setObjectiveSettings(objective_setting)
            # # check if the image_obj is needed back?!?!
            # image_obj = update_service.saveAndReturnObject(image_obj)

        ##########
        # Filter #
        ##########
        # check if we need to touch Filters
        if "Filter" in merged_metadata:
            filter_configs = _get_multiple_config_nodes(merged_metadata, "Filter")
            # get Filters from the instrument
            # WARNING: There can exist Filter without TransmittanceRange -> not cutIn/cutOut values

            filters = _copy_instrument_children_safe(instrument, "Filter", query_service)
            existing_metadata = {}
            matched_filters = {}

            if filters:
                matched_filters = match_filters_to_config(conn, filters, filter_configs)
                if len(filter_configs) > len(filters):
                    print(f"  Warning: There are more filters in the config than linked to the instrument of image '{image.getName()}'. "
                          "The script will try to match the existing filters to the config filters by their attributes, "
                          "and create new filters for the unmatched config filters.")
                    for i in range(len(filter_configs) - len(filters)):
                        new_filter = FilterI()
                        new_filter.setInstrument(instrument)
                        new_filter = update_service.saveAndReturnObject(new_filter)
                        # find the first unmatched config filter and link it to the new filter
                        for config_filter in filter_configs:
                            if config_filter["Id"] not in matched_filters:
                                matched_filters[config_filter["Id"]] = new_filter.getId()._val
                                print(f"Matched unmatched config filter {config_filter['Id']} to newly created filter {new_filter.getId()._val}.")
                                break
                        filters.append(new_filter)
                if len(filters) > len(filter_configs):
                    print(f"  Warning: There are more filters linked to the instrument of image '{image.getName()}' than defined in the config."
                          "Filters that cannot be matched will be ignored.")
                                
            else:
                # create new Filters according to config
                filters = []
                # create new Filter(s)
                for i in range(len(filter_configs)):
                    new_filter = FilterI()
                    new_filter.setInstrument(instrument)
                    new_filter = update_service.saveAndReturnObject(new_filter)
                    config_id = str(filter_configs[i].get("Id", i))
                    matched_filters[config_id] = new_filter.getId()._val
                    filters.append(new_filter)
                print(f"  no filter object linked to instrument, created {len(filters)} new one(s)")
            
            # loop through all filters
            # ASSUMPTION: Number of existing filters matches number of filters in the config
            for filter in filters:
                existing_metadata = _get_attribute_presence(filter, FILTER_ATTRS)
                # get matching config filter, with filter.getId()._val
                config_filter_id = next((k for k, v in matched_filters.items() if v == filter.getId()._val), None)
                # find the filter node where the "Id" attribute is the same as the config_filter_id
                config_filter = next(
                    (f for f in filter_configs if str(f.get("Id")) == str(config_filter_id)), None)
                if config_filter is None:
                    print(f"  Warning: Could not find matching filter config for filter {filter.getId()._val}. Skipping.")
                    continue
                # loop through filters in the config
                for key, value in config_filter.items():
                    if not _should_update(
                        overwrite,
                        existing_metadata,
                        key,
                        value=value,
                        obj=filter,
                        attr_map=FILTER_ATTRS,
                        types_service=types_service,
                        enum_key_map=FILTER_ENUM_KEYS
                    ):
                        continue
                    if key == "Manufacturer":
                        filter.setManufacturer(wrap(value))
                    elif key == "Model":
                        filter.setModel(wrap(value))
                    elif key == "Type":
                        ftype = types_service.getEnumeration("FilterType", value)
                        filter.setType(ftype)
                    elif key == "LotNumber":
                        filter.setLotNumber(wrap(value))
                    elif key == "SerialNumber":
                        filter.setSerialNumber(wrap(value))
                    elif key == "FilterWheel":
                        filter.setFilterWheel(wrap(value))
                    elif key == "TransmittanceRange":
                        t_range = TransmittanceRangeI()
                        # assuming we have a structure like this
                        # "TransmittanceRange":{
                        #    "CutIn":"450",
                        #    "CutOut":"490"
                        # }
                        # minimum CutIn and CutOut
                        cut_in = float(value.get("CutIn"))
                        cut_out = float(value.get("CutOut"))
                        t_range.setCutIn(LengthI(cut_in, UnitsLength.NANOMETER))
                        t_range.setCutOut(LengthI(cut_out, UnitsLength.NANOMETER))
                        # check for optional attributes
                        if "CutInTolerance" in value:
                            cut_in_tol = float(value.get("CutInTolerance"))
                            t_range.setCutInTolerance(LengthI(cut_in_tol, UnitsLength.NANOMETER))
                        if "CutOutTolerance" in value:
                            cut_out_tol = float(value.get("CutOutTolerance"))
                            t_range.setCutOutTolerance(LengthI(cut_out_tol, UnitsLength.NANOMETER))
                        if "Transmittance" in value:
                            transmittance = rdouble(float(value.get("Transmittance")))
                            t_range.setTransmittance(transmittance)
                        filter.setTransmittanceRange(t_range)
                update_service.saveObject(filter)
            
            # Persist filter links by saving children directly.
            instrument = _link_instrument_children_safe(conn, image_id, instrument, filters, "Filter", update_service)

        #############
        # FilterSet #
        #############

        # check if we need to touch FilterSets at all
        if "FilterSet" in merged_metadata:
            filter_set_configs = _get_multiple_config_nodes(merged_metadata, "FilterSet")
            filter_sets = _copy_instrument_children_safe(instrument, "FilterSet", query_service)
            matched_filter_sets = {}

            if filter_sets:
                matched_filter_sets = match_filtersets_to_config(filter_sets, filter_set_configs)
                if len(filter_set_configs) > len(filter_sets):
                    print(f"  Warning: There are more filterSets in the config than linked to the instrument of image '{image.getName()}'. "
                          "The script will try to match the existing filterSets to the config filterSets by their attributes, "
                          "and create new filterSets for the unmatched config filterSets.")
                    # create new filterSets and match them to the yet unmatched config filterSets
                    for _ in range(len(filter_set_configs) - len(filter_sets)):
                        new_filter_set = FilterSetI()
                        new_filter_set = update_service.saveAndReturnObject(new_filter_set)
                        # find the first unmatched config filterSet and link it to the new filterSet
                        for config_filter_set in filter_set_configs:
                            config_id = str(config_filter_set.get("Id"))
                            if config_id not in matched_filter_sets:
                                matched_filter_sets[config_id] = new_filter_set.getId()._val
                                print(f"Matched unmatched config filterSet {config_id} to newly created filterSet {new_filter_set.getId()._val}.")
                                break
                        filter_sets.append(new_filter_set)
                if len(filter_sets) > len(filter_set_configs):
                    print(f"  Warning: There are more filterSets linked to the instrument of image '{image.getName()}' than defined in the config."
                          "FilterSets that cannot be matched will be ignored.")
            else:
                # create new FilterSets according to config
                filter_sets = []
                # create new FilterSet(s)
                for i, config_filter_set in enumerate(filter_set_configs):
                    new_filter_set = FilterSetI()
                    new_filter_set.setInstrument(instrument)
                    new_filter_set = update_service.saveAndReturnObject(new_filter_set)
                    config_id = str(config_filter_set.get("Id", i))
                    matched_filter_sets[config_id] = new_filter_set.getId()._val
                    filter_sets.append(new_filter_set)
                print(f"  no filterSet object linked to instrument, created {len(filter_sets)} new one(s)")

            # loop through all filterSets
            for filter_set in filter_sets:
                loaded_filter_set = _load_filter_set_by_id(query_service, filter_set.getId()._val)
                if loaded_filter_set is not None:
                    filter_set = loaded_filter_set

                existing_metadata = _get_attribute_presence(filter_set, FILTER_SET_ATTRS)
                filter_set_dirty = False

                # get matching config filterSet, with filter_set.getId()._val
                config_filter_set_id = next((k for k, v in matched_filter_sets.items() if v == filter_set.getId()._val), None)
                # find the filterSet node where the "Id" attribute is the same as the config_filter_set_id
                config_filter_set = next(
                    (fs for fs in filter_set_configs if str(fs.get("Id")) == str(config_filter_set_id)), None)
                if config_filter_set is None:
                    print(f"  Warning: Could not find matching filterSet config for filterSet {filter_set.getId()._val}. Skipping.")
                    continue

                # loop through filterSets in the config
                for key, value in config_filter_set.items():
                    # check if we should update/delete the attribute
                    if not _should_update(overwrite,existing_metadata,key,
                        value=value,obj=filter_set,attr_map=FILTER_SET_ATTRS,
                        types_service=types_service,enum_key_map=None):
                        print(f"  skipping attribute '{key}' for filterSet with id {filter_set.getId()._val} because it is already set and overwrite is False.")
                        continue

                    if key == "Manufacturer":
                        filter_set.setManufacturer(wrap(value))
                        filter_set_dirty = True
                        metadata_added+=1
                    elif key == "Model":
                        filter_set.setModel(wrap(value))
                        filter_set_dirty = True
                        metadata_added+=1
                    elif key == "LotNumber":
                        filter_set.setLotNumber(wrap(value))
                        filter_set_dirty = True
                        metadata_added+=1
                    elif key == "SerialNumber":
                        filter_set.setSerialNumber(wrap(value))
                        filter_set_dirty = True
                        metadata_added+=1
                    elif key == "Dichroic":
                        # missing logic to match Dichroics
                        pass

                    if key == "ExcitationFilter":
                        # ASSUMPTION: the Filters are already set/handled
                        if filters and matched_filters:
                            if filter_set_dirty:
                                filter_set = update_service.saveAndReturnObject(filter_set)
                                filter_set_dirty = False
                            # reload FilterSet to reduce optimistic lock risk
                            refreshed_filter_set = _load_filter_set_by_id(query_service, filter_set.getId()._val)
                            if refreshed_filter_set is not None:
                                filter_set = refreshed_filter_set
                            # removing the links to the old filters
                            links = filter_set.copyExcitationFilterLink()
                            if links:
                                for link in links:
                                    filter_set.removeFilterSetExcitationFilterLinkFromBoth(link, bothSides=True)
                                # again some saving/reloading gymnastics to reduce optimistic lock risk
                                filter_set = update_service.saveAndReturnObject(filter_set)
                                refreshed_filter_set = _load_filter_set_by_id(query_service, filter_set.getId()._val)
                                if refreshed_filter_set is not None:
                                    filter_set = refreshed_filter_set
                            config_filter_ids = value

                            # adding the correct filters
                            for config_filter_id in config_filter_ids:
                                filter_obj_id = matched_filters[config_filter_id]
                                filter_obj = _load_filter_by_id(query_service, filter_obj_id)
                                if filter_obj is not None:
                                    fs_exc_link = FilterSetExcitationFilterLinkI()
                                    fs_exc_link.setParent(filter_set)
                                    fs_exc_link.setChild(filter_obj)
                                    update_service.saveObject(fs_exc_link)
                                    metadata_added+=1

                    elif key == "EmissionFilter":
                        # ASSUMPTION: the Filters are already set/handled
                        if filters and matched_filters:
                            if filter_set_dirty:
                                filter_set = update_service.saveAndReturnObject(filter_set)
                                filter_set_dirty = False
                            # reload FilterSet to reduce optimistic lock risk
                            refreshed_filter_set = _load_filter_set_by_id(query_service, filter_set.getId()._val)
                            if refreshed_filter_set is not None:
                                filter_set = refreshed_filter_set
                            # removing the links to the old filters
                            links = filter_set.copyEmissionFilterLink()
                            if links:
                                for link in links:
                                    filter_set.removeFilterSetEmissionFilterLinkFromBoth(link, bothSides=True)
                                # again some saving/reloading gymnastics to reduce optimistic lock risk
                                filter_set = update_service.saveAndReturnObject(filter_set)
                                refreshed_filter_set = _load_filter_set_by_id(query_service, filter_set.getId()._val)
                                if refreshed_filter_set is not None:
                                    filter_set = refreshed_filter_set
                            config_filter_ids = value

                            # adding the correct filters
                            for config_filter_id in config_filter_ids:
                                filter_obj_id = matched_filters[config_filter_id]
                                filter_obj = _load_filter_by_id(query_service, filter_obj_id)
                                if filter_obj is not None:
                                    fs_em_link = FilterSetEmissionFilterLinkI()
                                    fs_em_link.setParent(filter_set)
                                    fs_em_link.setChild(filter_obj)
                                    update_service.saveObject(fs_em_link)
                                    metadata_added+=1

                if filter_set_dirty:
                    filter_set = update_service.saveAndReturnObject(filter_set)

            # Persist filterSet links by saving children directly.
            instrument = _link_instrument_children_safe(conn, image_id, instrument, filter_sets, "FilterSet", update_service)

        ############
        # Dichroic #
        ############
        # not sure how to handle Dichroics yet, because they are linked to FilterSets but have no attributes themselves
        
        #########
        # Image #
        #########
        # check if we need to touch the Image attributes at all
        if "Image" in merged_metadata:
            # Work on a freshly loaded image object to reduce stale-graph lock issues.
            image_obj = conn.getObject("Image", image_id)._obj
            existing_metadata = _get_attribute_presence(image_obj, IMAGE_ATTRS)
            for key, value in merged_metadata.get("Image", {}).items():
                # check if we should update/delete the attribute
                if not _should_update(overwrite,existing_metadata,key,
                    value=value,obj=image_obj,attr_map=IMAGE_ATTRS,
                    types_service=types_service,enum_key_map=None):
                    continue

                if key == "Name":
                    image_obj.setName(wrap(value))
                    metadata_added+=1
                # elif key == "AcquisitionDate":
                #     # assuming the date is in ISO format
                #     acquisition_date = datetime.fromisoformat(value)
                #     image_obj.setAcquisitionDate(acquisition_date)
                #     metadata_added+=1
                elif key == "PhysicalSizeX":
                    pixels = image_obj.getPrimaryPixels()
                    pixel_size_x = LengthI()
                    pixel_size_x.value = float(value["Value"])
                    pixel_size_x.unit = types_service.getEnumeration("UnitsLength", value["Unit"])
                    pixels.setPhysicalSizeX(pixel_size_x)
                    update_service.saveObject(pixels)
                    metadata_added+=1
                elif key == "PhysicalSizeY":
                    pixels = image_obj.getPrimaryPixels()
                    pixel_size_y = LengthI()
                    pixel_size_y.value = float(value["Value"])
                    pixel_size_y.unit = types_service.getEnumeration("UnitsLength", value["Unit"])
                    pixels.setPhysicalSizeY(pixel_size_y)
                    update_service.saveObject(pixels)
                    metadata_added+=1
                elif key == "PhysicalSizeZ":
                    pixels = image_obj.getPrimaryPixels()
                    pixel_size_z = LengthI()
                    pixel_size_z.value = float(value["Value"])
                    pixel_size_z.unit = types_service.getEnumeration("UnitsLength", value["Unit"])
                    pixels.setPhysicalSizeZ(pixel_size_z)
                    update_service.saveObject(pixels)
                    metadata_added+=1
                elif key == "TimeIncrement":
                    pixels = image_obj.getPrimaryPixels()
                    time_increment = TimeI()
                    time_increment.value = rdouble(float(value["Value"]))
                    time_increment.unit = types_service.getEnumeration("UnitsTime", value["Unit"])
                    pixels.setTimeIncrement(time_increment)
                    update_service.saveObject(pixels)
                    metadata_added+=1
                elif key == "Objective":
                    objective_setting = image_obj.getObjectiveSettings()
                    objective_setting_id = objective_setting.getId()._val if objective_setting else None
                    if not objective_setting:
                        objective_setting = ObjectiveSettingsI()
                        objective_setting = update_service.saveAndReturnObject(objective_setting)
                        objective_setting_id = objective_setting.getId()._val
                    # get ObjectiveSettings with a query to avoid stale-graph issues when linking the objective later
                    # and get it loaded=True
                    params = omero.sys.ParametersI()
                    params.map = {"id": rlong(objective_setting_id)}
                    query = "SELECT os FROM ObjectiveSettings os LEFT JOIN FETCH os.objective o WHERE os.id = :id"
                    objective_setting = query_service.findByQuery(query, params)
                    objective_config_id = str(value)
                    objective_id = matched_objectives.get(objective_config_id)
                    if objective_id is None:
                        print(f"  Warning: Could not resolve objective id for config objective '{objective_config_id}'.")
                        continue
                    # Reload complete objective object and set it on this fresh image object.
                    params = omero.sys.ParametersI()
                    params.map = {"id": rlong(objective_id)}
                    query = "SELECT o FROM Objective o WHERE o.id = :id"
                    objective = query_service.findByQuery(query, params)
                    objective_setting.setObjective(objective)
                    objective_setting = update_service.saveAndReturnObject(objective_setting)
                    image_obj.setObjectiveSettings(objective_setting)
                    metadata_added+=1
            # save the changes
            update_service.saveObject(image_obj)
        # in case we updated the image object, get the updated wrapper
        image = conn.getObject("Image", image_id) if "Image" in merged_metadata else image

        ############
        # Channels #
        ############

        # check if we need to touch the Image attributes at all
        if "Channel" in merged_metadata:
        # we need the logicalChannel object to actually
        # set the attributes
            channels = image.getChannels(noRE=True)
            for i, channel in enumerate(channels):
                logical_channel = channel._obj.getLogicalChannel()
                existing_metadata = {}
                existing_metadata = _get_attribute_presence(logical_channel, LOGICAL_CHANNEL_ATTRS)
                # we assume that there has to be a logical channel for each channel
                ch = merged_metadata["Channel"][i]
                for key, value in ch.items():
                    # check if we should update/delete the attribute
                    if not _should_update(overwrite,existing_metadata,key,
                        value=value,obj=logical_channel,attr_map=LOGICAL_CHANNEL_ATTRS,
                        types_service=types_service,enum_key_map=LOGICAL_CHANNEL_ENUM_KEYS):
                        continue

                    if key == "Name":
                        logical_channel.setName(wrap(value))
                        metadata_added+=1
                    elif key == "PinHoleSize":
                        pin_hole_size = LengthI()
                        pin_hole_size.value = float(value)
                        pin_hole_size.unit = UnitsLength.MICROMETER
                        logical_channel.setPinHoleSize(pin_hole_size)
                        metadata_added+=1
                    elif key == "Illumination":
                        illumination = types_service.getEnumeration("Illumination", value)
                        logical_channel.setContrastMethod(illumination)
                        metadata_added+=1
                    elif key == "ContrastMethod":
                        contrast_method = types_service.getEnumeration("ContrastMethod", value)
                        logical_channel.setContrastMethod(contrast_method)
                        metadata_added+=1
                    elif key == "ExcitationWavelength":
                        excitation_wavelength = LengthI()
                        excitation_wavelength.value = float(value)
                        excitation_wavelength.unit = UnitsLength.NANOMETER
                        logical_channel.setExcitationWave(excitation_wavelength)
                        metadata_added+=1
                    elif key == "EmissionWavelength":
                        emission_wavelength = LengthI()
                        emission_wavelength.value = float(value)
                        emission_wavelength.unit = UnitsLength.NANOMETER
                        logical_channel.setEmissionWave(emission_wavelength)
                        metadata_added+=1
                    elif key == "Fluor":
                        logical_channel.setFluor(wrap(value))
                        metadata_added+=1
                    elif key == "NDFilter":
                        logical_channel.setNdFilter(rdouble(float(value)))
                        metadata_added+=1
                    elif key == "SamplesPerPixel":
                        logical_channel.setSamplesPerPixel(rint(int(value)))
                        metadata_added+=1
                    elif key == "AcquisitionMode":
                        acquisition_mode = types_service.getEnumeration("AcquisitionMode", value)
                        logical_channel.setAcquisitionMode(acquisition_mode)
                        metadata_added+=1
                    elif key == "PockelCellSetting":
                        logical_channel.setPockelCellSetting(rint(int(value)))
                        metadata_added+=1
                    # link the correct detector to the channel
                    elif key == "DetectorSettings":
                        # try and get existing detectorSettings
                        detector_settings = logical_channel.getDetectorSettings()
                        # if detector settings exist, get the loaded object
                        if detector_settings:
                            params = omero.sys.ParametersI()
                            params.map = {"id": rlong(detector_settings.getId()._val)}
                            query = "SELECT ds FROM DetectorSettings ds LEFT JOIN FETCH ds.detector d WHERE ds.id = :id"
                            detector_settings = query_service.findByQuery(query, params)
                        else:
                            # create new detectorSettings, if None are found
                            detector_settings = DetectorSettingsI()
                        for k, v in value.items():
                            if k == "Voltage":
                                voltage = ElectricPotentialI()
                                voltage.setValue(float(v))
                                voltage.setUnit(UnitsElectricPotential.VOLT)
                                detector_settings.setVoltage(voltage)
                                metadata_added+=1
                            elif k == "Gain":
                                detector_settings.setGain(rdouble(float(v)))
                                metadata_added+=1
                            elif k == "Offset":
                                detector_settings.setOffsetValue(rdouble(float(v)))
                                metadata_added+=1
                            elif k == "ReadoutRate":
                                readout_rate = FrequencyI()
                                readout_rate.setValue(float(v))
                                readout_rate.setUnit(UnitsFrequency.HERTZ)
                                detector_settings.setReadOutRate(readout_rate)
                                metadata_added+=1
                            elif k == "Binning":
                                binning = types_service.getEnumeration("Binning", v)
                                detector_settings.setBinning(binning)
                                metadata_added+=1
                            elif k == "Integration":
                                detector_settings.setIntegration(rint(int(v)))
                                metadata_added+=1
                            elif k == "Zoom":
                                detector_settings.setZoom(rdouble(float(v)))
                                metadata_added+=1
                            elif k ==  "Detector":
                                detector_id = matched_detectors[v]
                                # reload complete detector object to avoid optimistic lock exception
                                params = omero.sys.ParametersI()
                                params.map = {"id": rlong(detector_id)}
                                query = "SELECT d FROM Detector d WHERE d.id = :id"
                                detector = query_service.findByQuery(query, params)
                                detector_settings.setDetector(detector)
                                metadata_added+=1
                        #  link the modified detectorSettings back to the logical channel
                        logical_channel.setDetectorSettings(detector_settings)
                    elif key == "LightPath":
                        # check if a lightpath exists
                        lightpath = logical_channel.getLightPath()
                        if lightpath:
                            # get the hydrated object
                            params = omero.sys.ParametersI()
                            params.map = {"id": rlong(lightpath.getId()._val)}
                            query = (
                                "SELECT DISTINCT lp FROM LightPath lp "
                                "LEFT JOIN FETCH lp.excitationFilterLink exfl "
                                "LEFT JOIN FETCH lp.emissionFilterLink emfl "
                                "WHERE lp.id = :id"
                            )
                            loaded_lightpath = _find_one_by_query_safe(query_service, query, params, "LightPath")
                            if loaded_lightpath is not None:
                                lightpath = loaded_lightpath
                        if not lightpath:
                            lightpath = LightPathI()
                        for k, v in value.items():
                            if k == "ExcitationFilter":
                                # ASSUMPTION: the Filters are already set/handled
                                if filters and matched_filters:
                                    # removing the links to the old filters
                                    links = lightpath.copyExcitationFilterLink()
                                    if links:
                                        for link in links:
                                            lightpath.removeLightPathExcitationFilterLinkFromBoth(link, bothSides=True)
                                    config_filter_ids = v

                                    # adding the correct filters
                                    for config_filter_id in config_filter_ids:
                                        filter_obj_id = matched_filters[config_filter_id]
                                        filter_obj = _load_filter_by_id(query_service, filter_obj_id)
                                        if filter_obj is not None:
                                            lightpath.linkExcitationFilter(filter_obj)
                                            metadata_added+=1
                            elif k == "EmissionFilter":
                                # ASSUMPTION: the Filters are already set/handled
                                if filters and matched_filters:
                                    # removing the links to the old filters
                                    links = lightpath.copyEmissionFilterLink()
                                    if links:
                                        for link in links:
                                            lightpath.removeLightPathEmissionFilterLinkFromBoth(link, bothSides=True)
                                    config_filter_ids = v

                                    # adding the correct filters
                                    for config_filter_id in config_filter_ids:
                                        filter_obj_id = matched_filters[config_filter_id]
                                        filter_obj = _load_filter_by_id(query_service, filter_obj_id)
                                        if filter_obj is not None:
                                            lightpath.linkEmissionFilter(filter_obj)
                                            metadata_added+=1

                    elif key == "PhotometricInterpretation":
                        # not sure how to link this properly yet
                        pass
                        pass
                    elif key == "LightSource":
                        # not sure how to link this properly yet
                        pass
                    elif key == "FilterSet":
                        filterset_id = matched_filter_sets[value]
                        # reload complete FilterSet object to avoid optimistic lock exception
                        params = omero.sys.ParametersI()
                        params.map = {"id": rlong(filterset_id)}
                        query = "SELECT fs FROM FilterSet fs WHERE fs.id = :id"
                        filter_set = query_service.findByQuery(query, params)
                        logical_channel.setFilterSet(filter_set)
                        metadata_added+=1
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
        params = omero.sys.ParametersI()
        params.map = {"id": rlong(image_id)}
        query = "SELECT p FROM Image i JOIN i.pixels p JOIN FETCH p.planeInfo pi WHERE i.id = :id"
        pixels= query_service.findAllByQuery(query, params)
        # query returns empty list if no PlaneInfo exists

        # then we have to create new PlaneInfo objects for each channel
        # and link them to the Pixels
        if len(pixels) == 0:
            query = "SELECT p FROM Image i JOIN i.pixels p WHERE i.id = :id"
            pixels = query_service.findAllByQuery(query, params)[0]
            for i, channel in enumerate(merged_metadata.get("Channel", [])):
                # create new PlaneInfo for each channel and set ExposureTime
                plane_info = omero.model.PlaneInfoI()
                print("  no planeInfo object linked to pixels, created new one")
                # Link directly via FK to avoid touching an unloaded planeInfo collection.
                plane_info.setPixels(pixels)
                plane_info.setTheC(rint(i))
                plane_info.setTheT(rint(0))
                plane_info.setTheZ(rint(0))
                exposuretime_span = channel.get("ExposureTime", {}).get("Value", None)
                exposuretime_unit = find_time_unit(channel.get("ExposureTime", {}).get("Unit", None))
                if exposuretime_span is not None and exposuretime_unit is not None:
                    exposure_time = TimeI(float(exposuretime_span), exposuretime_unit)
                    plane_info.setExposureTime(exposure_time)
                    metadata_added+=1
                delta_T_span = channel.get("DeltaT", {}).get("Value", None)
                delta_T_unit = find_time_unit(channel.get("DeltaT", {}).get("Unit", None))
                if delta_T_span is not None and delta_T_unit is not None:
                    delta_T = TimeI(float(delta_T_span), delta_T_unit)
                    plane_info.setDeltaT(delta_T)
                    metadata_added+=1
                update_service.saveObject(plane_info)

        # if PlaneInfo exist we will loop through them and match them with 
        # Channel metadata according to their order
        elif len(pixels) > 0:
            plane_infos = pixels[0].copyPlaneInfo()
            for plane_info in plane_infos:
                # get the channel index, as copyPlaneInfo() returns a randomized list
                ch = plane_info._theC._val
                # set ExposureTime
                exposuretime_span = merged_metadata.get("Channel", {})[ch].get("ExposureTime", {}).get("Value", None)
                if exposuretime_span == DELETE_MARKER:
                    plane_info.setExposureTime(None)
                    metadata_added+=1
                elif exposuretime_span is not None:
                    # convert to rdouble if not None
                    exposuretime_span = float(exposuretime_span)
                    exposuretime_unit = find_time_unit(merged_metadata.get("Channel", {})[ch].get("ExposureTime", {}).get("Unit", None))
                    if exposuretime_span is not None and exposuretime_unit is not None:
                        #debug
                        print(f"  exposure time: \n    {exposuretime_span}\n    {exposuretime_unit}")
                        exposure_time = TimeI(exposuretime_span, exposuretime_unit)
                        plane_info.setExposureTime(exposure_time)
                        metadata_added+=1
                # set DeltaT
                delta_T_span = merged_metadata.get("Channel", {})[ch].get("DeltaT", {}).get("Value", None)
                if delta_T_span == DELETE_MARKER:
                    plane_info.setDeltaT(None)
                    metadata_added+=1
                elif delta_T_span is not None:
                    # convert to rdouble if not None
                    delta_T_span = float(delta_T_span)
                    delta_T_unit = find_time_unit(merged_metadata.get("Channel", {})[ch].get("DeltaT", {}).get("Unit", None))
                    if delta_T_span is not None and delta_T_unit is not None:
                        delta_T = TimeI(delta_T_span, delta_T_unit)
                        plane_info.setDeltaT(delta_T)
                        metadata_added+=1
            # save the Pixels object rather than the PlaneInfo objects
            update_service.saveObject(pixels[0])
        # for the unlikely but possible event that more than one Pixels objects are linked to the image
        else:
            print(f"Something went wrong with image '{image_id}', "
                  "there are more than one Pixels objects linked to the image.")
        # save the image to persist all changes
        # update_service.saveObject(image._obj)

        # add to the counters
        if metadata_added > 0:
            image_counter+=1
            total_metadata_added+=metadata_added
    # Main image loop ends here
    # compose return message
    message = "SUCCESS!\n"
    return message, image_counter, total_metadata_added


def _as_multiple_config_list(node_value):
    """Normalize a potentially single config node to a list for multiple-capable objects."""
    if node_value is None:
        return []
    items = node_value if isinstance(node_value, list) else [node_value]
    normalized = []
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        entry = dict(item)
        if "Id" not in entry:
            entry["Id"] = str(i)
        normalized.append(entry)
    return normalized


def _get_multiple_config_nodes(merged_metadata, node_name):
    """Return normalized list form for a multiple-capable config node and store it back."""
    normalized = _as_multiple_config_list(merged_metadata.get(node_name, []))
    if node_name in merged_metadata:
        merged_metadata[node_name] = normalized
    return normalized


def _copy_instrument_children_safe(instrument, child_name, query_service=None):
    """
    Safely copy instrument child collections even when the underlying Ice sequence
    is not loaded on a freshly saved raw InstrumentI.
    """
    copier_by_child = {
        "Detector": instrument.copyDetector,
        "Objective": instrument.copyObjective,
        "Filter": instrument.copyFilter,
        "FilterSet": instrument.copyFilterSet,
    }
    query_by_child = {
        "Detector": "SELECT d FROM Detector d WHERE d.instrument.id = :id",
        "Objective": "SELECT o FROM Objective o WHERE o.instrument.id = :id",
        "Filter": "SELECT f FROM Filter f WHERE f.instrument.id = :id",
        "FilterSet": "SELECT fs FROM FilterSet fs WHERE fs.instrument.id = :id",
    }

    copier = copier_by_child.get(child_name)
    if copier is None:
        return []

    try:
        copied = copier()
        return copied if copied else []
    except Exception as exc:
        # Newly created/just-saved InstrumentI can have unloaded child sequences.
        # Depending on OMERO/Ice version, the exception text may not include the
        # class name, so we check both exception type and message patterns.
        exc_text = f"{type(exc).__name__}: {exc}".lower()
        is_unloaded_collection = (
            "unloadedentityexception" in exc_text
            or "collection is currently null" in exc_text
            or "nullcollectionexception" in exc_text
            or "collection was unloaded" in exc_text
        )
        if not is_unloaded_collection:
            raise
        print(f"  Warning: Instrument {child_name} collection is unloaded. Refreshing via query.")

    if query_service is None or instrument is None or instrument.getId() is None:
        return []

    params = omero.sys.ParametersI()
    params.map = {"id": rlong(instrument.getId()._val)}
    query = query_by_child.get(child_name)
    if query is None:
        return []

    refreshed = query_service.findAllByQuery(query, params)
    return refreshed if refreshed else []


def _link_instrument_children_safe(conn, image_id, instrument, children, child_name, update_service):
    """
    Link children to an instrument without calling Instrument.addAll* methods,
    which can fail when child collections are unloaded on raw InstrumentI.
    """
    if instrument is None or not children:
        return instrument

    setter_by_child = {
        "Detector": "setInstrument",
        "Objective": "setInstrument",
        "Filter": "setInstrument",
        "FilterSet": "setInstrument",
    }
    setter_name = setter_by_child.get(child_name)
    if setter_name is None:
        return instrument

    # Always use a freshly loaded full Instrument object to avoid stale version writes.
    try:
        fresh_image = conn.getObject("Image", image_id)
        fresh_instrument = fresh_image.getInstrument()._obj if fresh_image.getInstrument() else instrument
    except Exception:
        fresh_instrument = instrument

    for child in children:
        current_instrument = None
        getter = getattr(child, "getInstrument", None)
        if callable(getter):
            current_instrument = getter()
        current_instrument_id = current_instrument.getId()._val if current_instrument and current_instrument.getId() else None
        fresh_instrument_id = fresh_instrument.getId()._val if fresh_instrument and fresh_instrument.getId() else None
        if current_instrument_id == fresh_instrument_id:
            continue
        setter = getattr(child, setter_name, None)
        if callable(setter):
            setter(fresh_instrument)
        update_service.saveObject(child)

    return fresh_instrument


def _find_one_by_query_safe(query_service, query, params, label):
    """Return one row from findAllByQuery, tolerating duplicate root rows from JOIN FETCH."""
    results = query_service.findAllByQuery(query, params)
    if not results:
        print(f"  Warning: Query for {label} returned no results.")
        return None
    if len(results) > 1:
        print(f"  Warning: Query for {label} returned {len(results)} rows; using first result.")
    return results[0]


def _load_filter_by_id(query_service, filter_id):
    """Reload a Filter by id so relationship saves do not carry stale Filter instances."""
    if query_service is None or filter_id is None:
        return None

    params = omero.sys.ParametersI()
    params.map = {"id": rlong(filter_id)}
    query = "SELECT f FROM Filter f WHERE f.id = :id"
    filter_obj = query_service.findByQuery(query, params)
    if filter_obj is None:
        print(f"  Warning: Could not reload Filter {filter_id} for linking.")
    return filter_obj


def _load_filter_set_by_id(query_service, filter_set_id):
    """Reload a FilterSet with excitation/emission links to keep relation writes on a fresh parent."""
    if query_service is None or filter_set_id is None:
        return None

    params = omero.sys.ParametersI()
    params.map = {"id": rlong(filter_set_id)}
    query = (
        "SELECT DISTINCT fs FROM FilterSet fs "
        "LEFT JOIN FETCH fs.excitationFilterLink exfl "
        "LEFT JOIN FETCH fs.emissionFilterLink emfl "
        "WHERE fs.id = :id"
    )
    filter_set = _find_one_by_query_safe(query_service, query, params, "FilterSet")
    if filter_set is None:
        print(f"  Warning: Could not reload FilterSet {filter_set_id} for linking.")
    return filter_set


def match_filters_to_config(conn, filters, config_filters):
    """
    This is a helper function to match existing Filter objects to the config entries for Filters.
    It matches them by their Attributes, trying for cutIn/cutOut values first
    if they are given in the config, otherwise by serialNumber or model.
    """
    query_service = conn.getQueryService()

    def _get_cut_values(filter_obj):
        """
        Helper function to get cutIn and cutOut values for a given Filter object,
        by using a Query.
        Returns None if no TransmittanceRange is linked.
        """
        tr = filter_obj.getTransmittanceRange()
        if tr is None:
            print(f"Filter '{filter_obj.getId()._val}' has no TransmittanceRange linked,"
                  " cannot use cutIn/cutOut values for matching.")
            return None, None
        tr_id = tr.getId()._val
        params = omero.sys.ParametersI()
        params.map = {"id": rlong(tr_id)}
        query = f"SELECT tr FROM TransmittanceRange tr WHERE tr.id = :id"
        loaded_tr = query_service.findByQuery(query, params)
        return loaded_tr.getCutIn().getValue(), loaded_tr.getCutOut().getValue()

    if not filters or not config_filters:
        return []
    matched_filters = {}

    for config_filter in config_filters:
        config_cut_in = config_filter.get("TransmittanceRange", {}).get("CutIn", None)
        config_cut_out = config_filter.get("TransmittanceRange", {}).get("CutOut", None)
        for filter_obj in filters:
            cut_in, cut_out = _get_cut_values(filter_obj)
            if cut_in is not None and cut_out is not None and config_cut_in is not None and config_cut_out is not None:
                if abs(cut_in - float(config_cut_in)) < 1e-3 and abs(cut_out - float(config_cut_out)) < 1e-3:
                    matched_filters[config_filter["Id"]] = filter_obj.getId()._val
                    print(f"Matched config filter {config_filter['Id']} to existing filter {filter_obj.getId()._val} by cutIn/cutOut values.")
                    break
            else:
                # fallback matching by serialNumber or model
                if filter_obj.getSerialNumber() and config_filter.get("SerialNumber") and filter_obj.getSerialNumber().getValue() == config_filter.get("SerialNumber"):
                    matched_filters[config_filter["Id"]] = filter_obj.getId()._val
                    print(f"Matched config filter {config_filter['Id']} to existing filter {filter_obj.getId()._val} by serialNumber.")
                    break
                elif filter_obj.getModel() and config_filter.get("Model") and filter_obj.getModel().getValue() == config_filter.get("Model"):
                    matched_filters[config_filter["Id"]] = filter_obj.getId()._val
                    print(f"Matched config filter {config_filter['Id']} to existing filter {filter_obj.getId()._val} by model.")
                    break

    if len(matched_filters) < len(config_filters):
        print("Warning: Not all filters in the config could be matched to existing filters of the image. "
              "Unmatched config filters will be linked as new filters to the FilterSet.")

    # end result, dict {"0": omero_filter0_id, "1": omero_filter1_id, ...}
    return matched_filters


def match_detectors_to_config(detectors, config_detectors):
    """
    This is a helper function to match existing Detector objects to the config entries for Detectors.
    It matches them by their Attributes, trying for serialNumber or model first if they are given in the config.
    """
    matched_detectors = {}
    if not detectors or not config_detectors:
        return []

    for config_detector in config_detectors:
        for detector in detectors:
            if detector.getSerialNumber() and config_detector.get("SerialNumber") and detector.getSerialNumber().getValue() == config_detector.get("SerialNumber"):
                matched_detectors[config_detector["Id"]] = detector.getId()._val
                print(f"  Matched config detector {config_detector['Id']} to existing detector {detector.getId()._val} by serialNumber.")
                break
            elif detector.getModel() and config_detector.get("Model") and detector.getModel().getValue() == config_detector.get("Model"):
                matched_detectors[config_detector["Id"]] = detector.getId()._val
                print(f"  Matched config detector {config_detector['Id']} to existing detector {detector.getId()._val} by model.")
                break

    if len(matched_detectors) < len(config_detectors):
        print("  Warning: Not all detectors in the config could be matched to existing detectors of the image. "
              "Unmatched config detectors will be created anew.")

    # end result, dict {"0": omero_detector0_id, "1": omero_detector1_id, ...}
    return matched_detectors


def match_objectives_to_config(objectives, config_objectives):
    """
    Match existing Objective objects to config Objective entries.

    Matching priority:
      1) SerialNumber
      2) Model
      3) Immersion -> NominalMagnification -> LensNA refinement
    """
    if not objectives or not config_objectives:
        return {}

    def _norm_str(x):
        if x is None:
            return None
        return str(x).strip().lower()

    def _norm_float(x):
        if x is None:
            return None
        try:
            return float(x)
        except Exception:
            return None

    matched_objectives = {}
    unmatched_objectives = list(objectives)

    # 1) Match by serial number
    for idx, config_objective in enumerate(config_objectives):
        config_id = str(config_objective.get("Id", idx))
        if config_id in matched_objectives:
            continue
        cfg_serial = _norm_str(config_objective.get("SerialNumber"))
        if not cfg_serial:
            continue
        for objective in list(unmatched_objectives):
            obj_serial = _norm_str(objective.getSerialNumber()._val)
            if obj_serial and obj_serial == cfg_serial:
                matched_objectives[config_id] = objective.getId()._val
                unmatched_objectives.remove(objective)
                print(f"Matched config objective '{config_id}' to existing objective '{objective.getId()._val}' by serialNumber.")
                break

    # 2) Match by model
    for idx, config_objective in enumerate(config_objectives):
        config_id = str(config_objective.get("Id", idx))
        if config_id in matched_objectives:
            continue
        cfg_model = _norm_str(config_objective.get("Model"))
        if not cfg_model:
            continue
        for objective in list(unmatched_objectives):
            obj_model = _norm_str(objective.getModel()._val)
            if obj_model and obj_model == cfg_model:
                matched_objectives[config_id] = objective.getId()._val
                unmatched_objectives.remove(objective)
                print(f"Matched config objective '{config_id}' to existing objective '{objective.getId()._val}' by model.")
                break

    # 3) Recursive refinement: immersion -> nominalMagnification -> lensNA
    for idx, config_objective in enumerate(config_objectives):
        config_id = str(config_objective.get("Id", idx))
        if config_id in matched_objectives:
            continue

        candidates = list(unmatched_objectives)

        cfg_imm = _norm_str(config_objective.get("Immersion"))
        if cfg_imm:
            candidates = [o for o in candidates if _norm_str((o.getImmersion()._val)) == cfg_imm]

        if len(candidates) > 1:
            cfg_nommag = _norm_float(config_objective.get("NominalMagnification"))
            if cfg_nommag is not None:
                narrowed = [
                    o for o in candidates
                    if _norm_float(o.getNominalMagnification()._val) == cfg_nommag
                ]
                if narrowed:
                    candidates = narrowed

        if len(candidates) > 1:
            cfg_lens_na = _norm_float(config_objective.get("LensNA"))
            if cfg_lens_na is not None:
                narrowed = [
                    o for o in candidates
                    if _norm_float(o.getLensNA()._val) == cfg_lens_na
                ]
                if narrowed:
                    candidates = narrowed

        if len(candidates) == 1:
            matched = candidates[0]
            matched_objectives[config_id] = matched.getId()._val
            unmatched_objectives.remove(matched)
            print(f"Matched config objective '{config_id}' to existing objective '{matched.getId()._val}'"
                  " by immersion/nominalMagnification/lensNA.")
        if len(candidates) > 1:
            print(f"Could not uniquely match config objective '{config_id}' to existing objectives based"
                  f" on immersion/nominalMagnification/lensNA. {len(candidates)} candidates remain unmatched.")

    if len(matched_objectives) < len(config_objectives):
        print("Warning: Not all objectives in the config could be matched to existing objectives of the image. "
              "Unmatched config objectives will be created anew in OMERO.")

    # end result, dict {"0": omero_objective0_id, "1": omero_objective1_id, ...}
    return matched_objectives


def match_filtersets_to_config(filter_sets, config_filter_sets):
    """
    Match existing FilterSet objects to config FilterSet entries.
    Matching priority:
      1) SerialNumber
      2) Model
    """
    matched_filter_sets = {}
    if not filter_sets or not config_filter_sets:
        return {}

    for config_filter_set in config_filter_sets:
        config_id = str(config_filter_set.get("Id"))
        for filter_set in filter_sets:
            if (filter_set.getSerialNumber() and config_filter_set.get("SerialNumber") and
                    filter_set.getSerialNumber().getValue() == config_filter_set.get("SerialNumber")):
                matched_filter_sets[config_id] = filter_set.getId()._val
                print(f"Matched config filterSet {config_id} to existing filterSet {filter_set.getId()._val} by serialNumber.")
                break
            if (filter_set.getModel() and config_filter_set.get("Model") and
                    filter_set.getModel().getValue() == config_filter_set.get("Model")):
                matched_filter_sets[config_id] = filter_set.getId()._val
                print(f"Matched config filterSet {config_id} to existing filterSet {filter_set.getId()._val} by model.")
                break

    if len(matched_filter_sets) < len(config_filter_sets):
        print("Warning: Not all filterSets in the config could be matched to existing filterSets of the image. "
              "Unmatched config filterSets will be created anew.")

    # end result, dict {"0": omero_filterset0_id, "1": omero_filterset1_id, ...}
    return matched_filter_sets

def _get_attribute_presence(obj, attr_map):
    """Return True/False for each config key depending on attribute presence."""
    return {key: (getattr(obj, attr, None) is not None) for key, attr in attr_map.items()}


def _empty_attribute_presence(attr_map):
    """Return False for all known attributes, used for newly created objects."""
    return {key: False for key in attr_map}


def _is_delete_marker(value):
    return isinstance(value, str) and value.strip().upper() == DELETE_MARKER


def _apply_delete_value(obj, key, attr_map, types_service=None, enum_key_map=None):
    if obj is None or attr_map is None:
        return
    attr_name = attr_map.get(key)
    if not attr_name:
        return

    if enum_key_map and key in enum_key_map and types_service is not None:
        enum_class = enum_key_map.get(key)
        fallback_value = "1x1" if enum_class == "Binning" else "Unknown"
        try:
            enum_value = types_service.getEnumeration(enum_class, fallback_value)
            setattr(obj, attr_name, enum_value)
        except Exception as exc:
            print(f"Warning: Could not set enum '{key}' to '{fallback_value}': {exc}")
        return

    setattr(obj, attr_name, None)


def _should_update(overwrite, presence_map, key, value=None, obj=None,
                   attr_map=None, types_service=None, enum_key_map=None):
    """Write when overwrite is enabled or when target is empty; DELETE applies inline deletion logic."""
    if _is_delete_marker(value):
        if presence_map.get(key, False):
            _apply_delete_value(obj, key, attr_map, types_service, enum_key_map)
        return False
    return overwrite or (not presence_map.get(key, False))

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
    if unit_str is None:
        return None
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

def find_length_unit(unit_str):
    """
    creates the correct omero.model.enums.UnitsLength from a string
    """
    if unit_str is None:
        return None
    unit = None
    if unit_str.lower()=="nm":
        unit = UnitsLength.NANOMETER
    elif unit_str.lower()=="µm" or unit_str.lower()=="um":
        unit = UnitsLength.MICROMETER
    elif unit_str.lower()=="mm":
        unit = UnitsLength.MILLIMETER
    elif unit_str.lower()=="cm":
        unit = UnitsLength.CENTIMETER
    elif unit_str.lower()=="m":
        unit = UnitsLength.METER
    else:
        print("The length unit could not be correctly identified. Please check"
              " your configuration file. Supported length units are:"
              " nm, µm (or um), mm, cm, m.")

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
        - For nodes containing "Multiple", fields are always resolved as lists.
            * Multiple=true: one list item per resolved channel entry.
            * Multiple=false: a single-item list.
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
        {"Name"|"Value": x, "Formula": "/1000", "Unit"|"unit": "ms"} -> {"Value": y, "Unit": "ms"}
        """
        if not isinstance(spec_resolved, dict):
            return spec_resolved

        value_key = "Name" if "Name" in spec_resolved else ("Value" if "Value" in spec_resolved else None)
        unit_key = "Unit" if "Unit" in spec_resolved else ("unit" if "unit" in spec_resolved else None)
        if value_key is None or unit_key is None:
            return spec_resolved

        value = spec_resolved[value_key]
        if "Formula" in spec_resolved:
            value = apply_formula(value, spec_resolved["Formula"])

        resolved_unit = spec_resolved[unit_key]
        if isinstance(resolved_unit, str) and "|" in resolved_unit:
            unit_candidates = [v for k, v in structured_annotations.items() if k.startswith(resolved_unit)]
            if len(unit_candidates) == 1:
                resolved_unit = unit_candidates[0]
            elif len(unit_candidates) > 1:
                resolved_unit = unit_candidates[0]
            else:
                missing_keys.append(resolved_unit)

        normalized = {"Value": value, "Unit": resolved_unit}
        for k, v in spec_resolved.items():
            if k not in {"Name", "Value", "Formula", "Unit", "unit"}:
                normalized[k] = v
        return normalized

    def _resolve_multiple_node(node):
        if "Multiple" not in node:
            return None

        is_multiple = node.get("Multiple") is True

        resolved_fields = {}
        n_channels = None

        for field, spec in node.items():
            if field == "Multiple":
                # Keep this key so downstream logic can inspect it if needed.
                resolved_fields[field] = node.get("Multiple")
                continue

            # A) measurement object with Name/Formula/Unit
            if isinstance(spec, dict) and ("Name" in spec or "Value" in spec):
                value_key = "Name" if "Name" in spec else "Value"
                unit_key = "Unit" if "Unit" in spec else ("unit" if "unit" in spec else None)
                raw_values = _collect_prefixed_values(spec[value_key])
                if not raw_values:
                    missing_keys.append(spec[value_key])
                    continue

                values = []
                resolved_units = None
                if unit_key is not None:
                    unit_spec = spec[unit_key]
                    if isinstance(unit_spec, str) and "|" in unit_spec:
                        unit_candidates = _collect_prefixed_values(unit_spec)
                        if unit_candidates:
                            resolved_units = unit_candidates
                        else:
                            missing_keys.append(unit_spec)
                for idx, raw_val in enumerate(raw_values):
                    value = raw_val
                    if "Formula" in spec:
                        value = apply_formula(value, spec["Formula"])
                    if unit_key is not None:
                        if resolved_units:
                            unit_idx = idx if idx < len(resolved_units) else 0
                            unit_value = resolved_units[unit_idx]
                        else:
                            unit_value = spec[unit_key]
                        value = {"Value": value, "Unit": unit_value}
                    values.append(value)

                resolved_fields[field] = values
                if is_multiple:
                    if n_channels is None:
                        n_channels = len(values)
                    else:
                        n_channels = min(n_channels, len(values))
                continue

            # B) direct string prefix (e.g. "Name": "Information|Image|Channel|Name #")
            if isinstance(spec, str):
                if is_multiple:
                    values = _collect_prefixed_values(spec)
                    if not values:
                        missing_keys.append(spec)
                        continue

                    resolved_fields[field] = values
                    if n_channels is None:
                        n_channels = len(values)
                    else:
                        n_channels = min(n_channels, len(values))
                else:
                    # For Multiple=false, treat strings as single lookup paths.
                    resolved_fields[field] = resolve(spec)
                continue

            # C) constant / nested non-multiple node
            resolved_fields[field] = resolve(spec)

        if not is_multiple:
            single_item = {}
            for field, field_value in resolved_fields.items():
                if isinstance(field_value, list):
                    single_item[field] = field_value[0] if field_value else None
                else:
                    single_item[field] = field_value
            return [single_item]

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
    Deep-merge static + resolved dynamic metadata with static priority.

    Rules:
    - Nodes that can be multiples are always lists in the merged structure.
    - List entries are merged by Id (or fallback to index-based synthetic Id).
    - For conflicting scalar values, static values win.

    Returns: (merged_metadata, conflicts)
    """
    conflicts = []

    def _normalize_multiple_nodes(node, depth=0):
        if isinstance(node, dict):
            out = {}
            for k, v in node.items():
                normalized_value = _normalize_multiple_nodes(v, depth + 1)
                # Only normalize top-level object collections, not nested references
                # like Image.Objective or Channel.FilterSet/DetectorSettings.Detector.
                if depth == 0 and k in MULTIPLE_LIST_NODES:
                    if normalized_value is None:
                        out[k] = []
                    elif isinstance(normalized_value, list):
                        out[k] = normalized_value
                    else:
                        out[k] = [normalized_value]
                else:
                    out[k] = normalized_value
            return out
        if isinstance(node, list):
            return [_normalize_multiple_nodes(x, depth + 1) for x in node]
        return copy.deepcopy(node)

    def _ensure_ids_for_multiple_nodes(node, depth=0):
        if isinstance(node, dict):
            for k, v in node.items():
                if depth == 0 and k in MULTIPLE_LIST_NODES and isinstance(v, list):
                    for idx, item in enumerate(v):
                        if isinstance(item, dict) and "Id" not in item:
                            item["Id"] = str(idx)
                _ensure_ids_for_multiple_nodes(v, depth + 1)
        elif isinstance(node, list):
            for item in node:
                _ensure_ids_for_multiple_nodes(item, depth + 1)

    def _merge_list_by_id(static_list, dynamic_list, path):
        def _item_key(item, idx):
            if isinstance(item, dict):
                if "Id" in item:
                    return str(item.get("Id"))
                return f"__index_{idx}"
            return f"__scalar_{idx}"

        def _template_item(item):
            if not isinstance(item, dict):
                return item
            # Keep dynamic per-item identity/control fields (e.g. Id/Multiple)
            # while inheriting static defaults for the actual metadata fields.
            return {k: v for k, v in item.items() if k not in {"Id", "Multiple"}}

        static_map = {_item_key(item, i): item for i, item in enumerate(static_list)}
        dynamic_map = {_item_key(item, i): item for i, item in enumerate(dynamic_list)}

        broadcast_template = None
        if len(static_list) == 1 and isinstance(static_list[0], dict):
            broadcast_template = _template_item(static_list[0])

        merged_keys = list(static_map.keys())
        for key in dynamic_map:
            if key not in static_map:
                merged_keys.append(key)

        merged_list = []
        for key in merged_keys:
            if key in static_map and key in dynamic_map:
                merged_list.append(merge(static_map[key], dynamic_map[key], f"{path}[{key}]"))
            elif key in static_map:
                merged_list.append(copy.deepcopy(static_map[key]))
            else:
                dynamic_item = dynamic_map[key]
                if broadcast_template is not None and isinstance(dynamic_item, dict):
                    merged_list.append(merge(broadcast_template, dynamic_item, f"{path}[{key}]"))
                else:
                    merged_list.append(copy.deepcopy(dynamic_item))
        return merged_list

    def merge(static_node, dynamic_node, path=""):
        if static_node is None:
            return copy.deepcopy(dynamic_node)
        if dynamic_node is None:
            return copy.deepcopy(static_node)

        if isinstance(static_node, dict) and isinstance(dynamic_node, dict):
            merged = {}
            all_keys = list(static_node.keys())
            for key in dynamic_node.keys():
                if key not in merged and key not in all_keys:
                    all_keys.append(key)

            for key in all_keys:
                next_path = f"{path}.{key}" if path else key
                if key in static_node and key in dynamic_node:
                    merged[key] = merge(static_node[key], dynamic_node[key], next_path)
                elif key in static_node:
                    merged[key] = copy.deepcopy(static_node[key])
                else:
                    merged[key] = copy.deepcopy(dynamic_node[key])
            return merged

        if isinstance(static_node, list) and isinstance(dynamic_node, list):
            return _merge_list_by_id(static_node, dynamic_node, path or "<root>")

        if isinstance(static_node, list) and isinstance(dynamic_node, dict):
            dynamic_list = [dynamic_node]
            return _merge_list_by_id(static_node, dynamic_list, path or "<root>")

        if isinstance(static_node, dict) and isinstance(dynamic_node, list):
            static_list = [static_node]
            return _merge_list_by_id(static_list, dynamic_node, path or "<root>")

        if type(static_node) != type(dynamic_node):
            conflicts.append(path or "<root>")

        # Static value always has priority for scalar conflicts.
        return copy.deepcopy(static_node)

    static_norm = _normalize_multiple_nodes(static_metadata or {})
    dynamic_norm = _normalize_multiple_nodes(resolved_dynamic_metadata or {})
    _ensure_ids_for_multiple_nodes(static_norm)
    _ensure_ids_for_multiple_nodes(dynamic_norm)

    merged_metadata = merge(static_norm, dynamic_norm)
    _ensure_ids_for_multiple_nodes(merged_metadata)
    return merged_metadata, conflicts


def resolve_cross_references(merged_metadata):
    """
    Resolve object references in merged metadata to Id strings.

    Supported references:
    - Channel[].DetectorSettings.Detector  -> Detector[].Id
    - Channel[].FilterSet                  -> FilterSet[].Id
    - Image.Objective                      -> Objective[].Id

    If no match or multiple matches are found, a warning is printed and the
    unresolved reference key is removed.
    """
    if not isinstance(merged_metadata, dict):
        return merged_metadata

    def _resolve_reference_value(ref_value, candidates, label):
        if not isinstance(candidates, list) or not candidates:
            print(f"Warning: Could not resolve {label}: no candidates available.")
            return None

        if isinstance(ref_value, str):
            matches = [c for c in candidates if isinstance(c, dict) and str(c.get("Id")) == str(ref_value)]
            if len(matches) == 1:
                return str(matches[0].get("Id"))
            if len(matches) == 0:
                print(f"Warning: Could not resolve {label}: '{ref_value}' does not match any Id.")
            else:
                print(f"Warning: Could not resolve {label}: multiple matches for Id '{ref_value}'.")
            return None

        if isinstance(ref_value, dict):
            provided = {k: v for k, v in ref_value.items() if v is not None and str(v) != ""}
            if not provided:
                print(f"Warning: Could not resolve {label}: empty reference spec.")
                return None

            matches = []
            for candidate in candidates:
                if not isinstance(candidate, dict):
                    continue
                ok = True
                for key, value in provided.items():
                    if str(candidate.get(key)) != str(value):
                        ok = False
                        break
                if ok:
                    matches.append(candidate)

            if len(matches) == 1:
                return str(matches[0].get("Id"))
            if len(matches) == 0:
                print(f"Warning: Could not resolve {label}: no match for {provided}.")
            else:
                print(f"Warning: Could not resolve {label}: multiple matches for {provided}.")
            return None

        print(f"Warning: Could not resolve {label}: unsupported reference value '{ref_value}'.")
        return None

    detectors = merged_metadata.get("Detector", [])
    filter_sets = merged_metadata.get("FilterSet", [])
    objectives = merged_metadata.get("Objective", [])

    channels = merged_metadata.get("Channel", [])
    if isinstance(channels, list):
        for i, channel in enumerate(channels):
            if not isinstance(channel, dict):
                continue

            det_settings = channel.get("DetectorSettings")
            if isinstance(det_settings, dict) and "Detector" in det_settings:
                resolved_detector_id = _resolve_reference_value(
                    det_settings.get("Detector"),
                    detectors,
                    f"Channel[{i}].DetectorSettings.Detector"
                )
                if resolved_detector_id is None:
                    det_settings.pop("Detector", None)
                else:
                    det_settings["Detector"] = resolved_detector_id

            if "FilterSet" in channel:
                resolved_filterset_id = _resolve_reference_value(
                    channel.get("FilterSet"),
                    filter_sets,
                    f"Channel[{i}].FilterSet"
                )
                if resolved_filterset_id is None:
                    channel.pop("FilterSet", None)
                else:
                    channel["FilterSet"] = resolved_filterset_id

    image_node = merged_metadata.get("Image")
    if isinstance(image_node, dict) and "Objective" in image_node:
        resolved_objective_id = _resolve_reference_value(
            image_node.get("Objective"),
            objectives,
            "Image.Objective"
        )
        if resolved_objective_id is None:
            image_node.pop("Objective", None)
        else:
            image_node["Objective"] = resolved_objective_id

    return merged_metadata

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

        version="0.2.2",
        authors=["Jens Wendt"],
        institutions=["University of Münster"],
        contact="jens.wendt@uni-muenster.de",
    )

    try:
        # get the script parameters 
        script_params = client.getInputs(unwrap=True)
        print(f"script parameters:\n{json.dumps(script_params, indent=2)}"
              "\n######################\n")

        # wrap client to use the Blitz Gateway
        conn = BlitzGateway(client_obj=client)

        # get the correct microscope from the config
        microscope =  config_json[script_params["Specification"]]

        # call the main function to add technical metadata to the images
        message, image_counter, total_metadata_added = set_new_metadata(conn, script_params, microscope)

        if script_params["Overwrite_existing_technical_metadata"]:
            message += f"\nModified technical metadata for {image_counter} images, overwritten or added {total_metadata_added} metadata attributes."
        else:
            message += f"\nAdded {total_metadata_added} metadata attributes to {image_counter} images (only previously empty attributes)."

        client.setOutput("Message", rstring(message))


    finally:
        client.closeSession()


if __name__ == "__main__":
    run_script()

# ToDos:
# - check if I can remove the "Series Metadata" section from the original metadata GUI
# - why is there a duplicate line "Serial number" for Microscope in the GUI???
# - Dichro logic nochmal überprüfen, angelehnt an die Änderungen für Objectives, Detectors, Filters...
# - Image descriptions
# - Image PixelSizeX/Y/Z, TimeIncrement setzen
# - Channel names

# - better print messages

# UNRESOLVED:
# - check logic for unnecessary savings of objects --> https://forum.image.sc/t/how-to-choose-an-update-strategy-for-omero-objects/119760/2
# - REMOVE attributes:
#       - setattr(obj, attr, None)
#       - for enum types: set to "Unknown" (true "Deletion" not possible, gets displayed as "Unknown" in the GUI))
#       - how to delete objects properly --> Objects like Filter, Objective, Detector cannot be deleted
#           see https://forum.image.sc/t/how-to-delete-specific-omero-objects/119714

# Fun Facts:
# - Multiples like Filters are not being created in the same order on Import of the same Image
# - Multiples like Filters or logicalChannels are being returned in random order --> need for matching algorithms
# - you have to hydrate child objects (e.g. TransmittanceRange of Filter) to access their attributes (e.g. cutIn/cutOut)
#       only direct child objects of Instrument are loaded (Filter, Objective, Detector), 
#       but not the next level (TransmittanceRange, Immersion, NominalMagnification, LensNA) --> need to query them separately by Id
# - In a FileSet one Instrument (unique ID) can be linked to multiple Images