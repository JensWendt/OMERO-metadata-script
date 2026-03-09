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



def get_attribute_presence(obj, attr_map):
    """Return True/False for each config key depending on attribute presence."""
    return {key: (getattr(obj, attr, None) is not None) for key, attr in attr_map.items()}


def empty_attribute_presence(attr_map):
    """Return False for all known attributes, used for newly created objects."""
    return {key: False for key in attr_map}


def should_update(overwrite, presence_map, key):
    """Write when overwrite is enabled or when the target attribute is currently empty."""
    return overwrite or (not presence_map.get(key, False))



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
    image_counter = 0
    total_metadata_added = 0
    for image_id in image_ids:

        metadata_added = 0

        # get original metadata of the image
        structured_annotations = get_original_metadata(image_id, conn)

        # resolve dynamic section
        resolved_dynamic, missing_dynamic = match_dynamic_metadata(structured_annotations,config.get("Dynamic", {}))

        # merge with static section (failsafe enabled)
        merged_metadata, conflicts = merge_static_dynamic_metadata(config.get("Static", {}),resolved_dynamic)

        #start with the instrument which links all together
        image = conn.getObject("Image", image_id)

        # debug
        print(f"processing image '{image.getName()}', id {image_id}")
        print(f"  merged metadata for image '{image.getName()}', id {image_id}:\n"
              , json.dumps(merged_metadata, indent=2, default=str))

        # get the InstrumentI object
        instrument = image.getInstrument()._obj
        # if no instrument exists, create a new one
        if not instrument:
            instrument = InstrumentI()
            print("  no instrument object linked to image, created new one")

        ##############
        # Microscope #
        ##############
        existing_metadata = {}
        microscope = instrument.getMicroscope()
        if microscope:
            existing_metadata = get_attribute_presence(microscope, MICROSCOPE_ATTRS)
        if not microscope:
            microscope = MicroscopeI()
            print("  no microscope object linked to instrument, created new one")
            existing_metadata = empty_attribute_presence(MICROSCOPE_ATTRS)
        
        for key, value in merged_metadata.get("Microscope", {}).items():
            if not should_update(overwrite, existing_metadata, key):
                continue
            if key == "Manufacturer":
                microscope.setManufacturer(wrap(value))
                metadata_added+=1
            elif key == "Model":
                microscope.setModel(wrap(value))
                metadata_added+=1
            elif key == "Type":
                # weirdly this seems to be the most elegant/quick way to get the type object from the enums
                mtype = query_service.findByQuery("from MicroscopeType as t where lower(t.value) like lower('%s')" % value, None)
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
            detectors_exist = True
            detector = detectors[0]
            existing_metadata = get_attribute_presence(detector, DETECTOR_ATTRS)
        if not detectors:
            # for now just assume one Detector
            detector = DetectorI()
            print("  no detector object linked to instrument, created new one")
            existing_metadata = empty_attribute_presence(DETECTOR_ATTRS)

        for key, value in merged_metadata.get("Detector", {}).items():
            if not should_update(overwrite, existing_metadata, key):
                continue
            if key == "Manufacturer":
                detector.setManufacturer(wrap(value))
                metadata_added+=1
            elif key == "Model":
                detector.setModel(wrap(value))
                metadata_added+=1
            elif key == "Type":
                # weirdly this seems to be the most elegant/quick way to get the type object from the enums
                dtype = query_service.findByQuery("from DetectorType as t where lower(t.value) like lower('%s')" % value, None)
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
                detector.setVoltage(rdouble(float(value)))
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
            objectives_exist = True
            objective = objectives[0]
            existing_metadata = get_attribute_presence(objectives[0], OBJECTIVE_ATTRS)
        if not objectives:
            objectives_exist = False
            # for now just assume one Objective
            objective = ObjectiveI()
            print("  no objective object linked to instrument, created new one")
            existing_metadata = empty_attribute_presence(OBJECTIVE_ATTRS)

        for key, value in merged_metadata.get("Objective", {}).items():
            if not should_update(overwrite, existing_metadata, key):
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
                # weirdly this seems to be the most elegant/quick way to get the type object from the enums
                immersion = query_service.findByQuery("from Immersion as i where lower(i.value) like lower('%s')" % value, None)
                objective.setImmersion(immersion)
                metadata_added+=1
            elif key == "Correction":
                # weirdly this seems to be the most elegant/quick way to get the type object from the enums
                correction = query_service.findByQuery("from Correction as c where lower(c.value) like lower('%s')" % value, None)
                objective.setCorrection(correction)
                metadata_added+=1
            elif key == "WorkingDistance":
                wd = LengthI()
                wd.setValue(float(value))
                wd.setUnit(UnitsLength.MICROMETER)
                objective.setWorkingDistance(wd)
                metadata_added+=1
            elif key == "Iris":
                objective.setIris(wrap(value))
                metadata_added+=1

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
            existing_metadata = get_attribute_presence(logical_channel, LOGICAL_CHANNEL_ATTRS)
            # we assume that there has to be a logical channel for each channel
            ch = merged_metadata["Channel"][i]
            for key, value in ch.items():
                if not should_update(overwrite, existing_metadata, key):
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
                    illumination = query_service.findByQuery("from Illumination as i where lower(i.value) like lower('%s')" % value, None)
                    logical_channel.setContrastMethod(illumination)
                    metadata_added+=1
                elif key == "ContrastMethod":
                    contrast_method = query_service.findByQuery("from ContrastMethod as c where lower(c.value) like lower('%s')" % value, None)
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
                    acquisition_mode = query_service.findByQuery("from AcquisitionMode as a where lower(a.value) like lower('%s')" % value, None)
                    logical_channel.setAcquisitionMode(acquisition_mode)
                    metadata_added+=1
                elif key == "PockelCellSetting":
                    logical_channel.setPockelCellSetting(rint(int(value)))
                    metadata_added+=1
                # link the correct detector to the channel
                elif key == "Detector":
                    # for now just simply select the first (modified above) detector for all channels
                    detectors = instrument.copyDetector()
                    detector = detectors[0]
                    detector_settings = DetectorSettingsI()
                    detector_settings.setDetector(detector)
                    logical_channel.setDetectorSettings(detector_settings)
                    metadata_added+=1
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
        query = "SELECT p FROM Image i JOIN i.pixels p JOIN FETCH p.planeInfo pi WHERE i.id = :id"
        pixels= query_service.findAllByQuery(query, params)        
        # query returns empty list if no PlaneInfo exists

        # then we have to create new PlaneInfo objects for each channel
        # and link them to the Pixels
        if len(pixels) == 0:
            pixels = image.getPrimaryPixels()._obj
            for i, channel in enumerate(merged_metadata.get("Channel", [])):
                # create new PlaneInfo for each channel and set ExposureTime
                plane_info = omero.model.PlaneInfoI()
                print("  no planeInfo object linked to pixels, created new one")
                time_span = channel.get("ExposureTime", {}).get("value", None)
                time_unit = find_time_unit(channel.get("ExposureTime", {}).get("unit", None))
                exposure_time = omero.model.TimeI(time_span, time_unit)
                plane_info.setExposureTime(exposure_time)
                metadata_added+=1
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
                metadata_added+=1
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
        
        # add to the counters
        if metadata_added > 0:
            image_counter+=1
            total_metadata_added+=metadata_added
    # compose return message
    message = "DONE"
    return message, image_counter, total_metadata_added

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
# - check how to order of detectors/objectives/etc. is determined while GETTING and SETTING
# - come up with a logic to not dynamically/statically SET values but REMOVE them (DeltaT for example)
# - with DeltaT as example come up with logic for Units --> "Value":"02", "Unit":"s"