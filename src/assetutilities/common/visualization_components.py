# Standard library imports
from __future__ import annotations

import copy

# Standard logging: kept only to set the levels of Matplotlib and Pillow, which
# log through the standard module. This module's own messages use loguru.
import logging
from typing import Any

from loguru import logger

# Reader imports
from assetutilities.common.update_deep import update_deep_dictionary
from assetutilities.common.visualization.visualization_polar import VisualizationPolar
from assetutilities.common.visualization.visualization_xy import VisualizationXY


class VisualizationComponents:
    def __init__(self, cfg: Any = None) -> None:
        self.cfg = cfg

    def visualization_router(self, cfg: Any) -> None:
        logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)
        logging.getLogger("PIL").setLevel(logging.WARNING)
        # logging.getLogger('matplotlib.font_manager').disabled = True

        logger.info("Starting visualization application ...")

        cfg = self.get_cfg_with_master_data(cfg)

        # TODO Data Transformation

        plt_settings = cfg["settings"]
        if "polar" in cfg["settings"]["type"]:
            visualization_polar = VisualizationPolar()
            visualization_polar.polar_plot_set_up_and_save(cfg, plt_settings)
        elif "xy" in cfg["settings"]["type"]:
            visualization_xy = VisualizationXY()
            visualization_xy.xy_plot_set_up_and_save(cfg, plt_settings)
        elif "xy_x_datetime" in cfg["settings"]["type"]:
            visualization_xy = VisualizationXY()
            visualization_xy.xy_plot_set_up_and_save(cfg, plt_settings)

        else:
            raise (Exception("Other plots coding to be completed ... FAIL"))

        logger.info("Starting visualization application ...")

    def get_cfg_with_master_data(self, cfg: Any) -> Any:
        if "master_settings" in cfg:
            master_groups = cfg["master_settings"]["groups"]
            data_settings = cfg["data"]

            for group_index in range(0, len(data_settings["groups"])):
                group = data_settings["groups"][group_index]
                # Merge into a fresh copy of the master settings each time, so one
                # group's own settings (label, color, ...) never reach the next.
                data_settings["groups"][group_index] = update_deep_dictionary(
                    copy.deepcopy(master_groups), copy.deepcopy(group)
                )

        return cfg
