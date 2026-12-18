# Standard library imports
import os
from itertools import cycle, islice

# Third party imports
import matplotlib.pyplot as plt  # noqa
import numpy as np
import pandas as pd  # noqa
from colorama import Fore, Style
from colorama import init as colorama_init
from loguru import logger
from matplotlib.offsetbox import AnnotationBbox, OffsetImage
from PIL import Image

from assetutilities.common.utilities import get_colors, is_file_valid_func

colorama_init()


class VisualizationCommon:
    def __init__(self):
        pass

    def add_legend(self, plt, plt_settings):
        if plt_settings.__contains__("legend") and plt_settings["legend"]:
            if plt_settings.__contains__("legend_location"):
                legend_location = plt_settings["legend_location"]
            else:
                legend_location = None

            if legend_location == "lower center":
                plt.legend(loc="best", fontsize=8)
            elif (legend_location is None) or (legend_location == "best"):
                plt.legend(loc="best", fontsize=8)

        return plt

    def add_x_y_scale_formats(self):
        if self.plt_settings.__contains__("yscale"):
            if self.plt_settings["yscale"]["log"]:
                self.plt.yscale("log")
        if self.plt_settings.__contains__("xscale"):
            if self.plt_settings["xscale"]["log"]:
                self.plt.xscale("log")

    def add_x_y_lim_formats(self, cfg, plt):
        if cfg.settings.__contains__("ylim"):
            ylim = cfg.settings.get("ylim", None)
            if ylim is not None:
                if plt.__name__ == "matplotlib.pyplot":
                    plt.ylim(ylim)
                else:
                    plt.set_ylim(ylim)
        if cfg.settings.__contains__("xlim"):
            xlim = cfg.settings.get("xlim", None)
            if xlim is not None:
                if plt.__name__ == "matplotlib.pyplot":
                    plt.xlim(xlim)
                else:
                    plt.set_xlim(xlim)

        return plt

    def add_axes_to_plt(self, plt_properties, cfg):
        for axes_idx in range(0, len(cfg.add_axes)):
            cfg_plt = cfg.add_axes[axes_idx]
            plt_settings = cfg_plt["settings"]
            plt_settings.update({"add_axes": True})
            plt_settings.update({"plt_properties": plt_properties})

            # data_df = self.get_polar_data(cfg_plt)
            # plt_settings["traces"] = int(len(data_df.columns) / 2)

            # plt = self.get_polar_plot_matplotlib(data_df, plt_settings, cfg_plt)

    def get_plt_with_arrows(self, plt, plt_settings):
        # https://matplotlib.org/stable/api/_as_gen/matplotlib.pyplot.arrow.html
        # Add arrows with direct data
        # Try inset_axes: https://matplotlib.org/2.0.2/examples/pylab_examples/axes_demo.html
        if "arrows" not in plt_settings:
            return plt

        arrows = plt_settings["arrows"]
        for arrow in arrows:
            # arr1 = plt.arrow(3, 0, 5, 45, color='blue')
            # # arrow at 45 degree
            theta = arrow["theta"]
            r = arrow["r"]
            color = arrow["color"]

            plt.arrow(
                theta[0] / 180.0 * np.pi,
                r[0],
                theta[1] / 180.0 * np.pi,
                r[1] - r[0],
                alpha=0.75,
                width=0.015,
                color=color,
                lw=2,
                zorder=5,
            )

        return plt

    def get_plot_name_path(self, cfg):
        file_name = cfg["settings"]["file_name"]
        if file_name is None:
            file_name = cfg["Analysis"]["file_name"]
        extensions = cfg["settings"]["plt_save_extensions"]
        plot_folder = os.path.join(cfg["Analysis"]["result_folder"], "Plot")

        plot_name_paths = [
            os.path.join(plot_folder, file_name + extension) for extension in extensions
        ]

        return plot_name_paths

    def get_colors(self, set="single", n=15):
        """Return plot colours; see :func:`assetutilities.common.utilities.get_colors`."""
        return get_colors(set, n)

    def marker_settings(self, plt_settings):
        markerfacecolor = None
        markersize = None
        if plt_settings.__contains__("marker"):
            if (plt_settings["marker"] is not None) and (
                plt_settings["marker"].__contains__("edge_color")
            ):
                markerfacecolor = plt_settings["marker"]["edge_color"]
            if plt_settings.__contains__("color"):
                markerfacecolor = plt_settings["color"]
            if plt_settings["marker"] is not None and plt_settings[
                "marker"
            ].__contains__("size"):
                markersize = plt_settings["marker"]["size"]
            else:
                markersize = 2

        marker_settings = {"markerfacecolor": markerfacecolor, "markersize": markersize}

        return marker_settings

    def add_image_to_polar_plot(self, cfg, plt_settings, plt_properties):
        if "add_image" in cfg["settings"] and cfg["settings"]["add_image"].get(
            "flag", False
        ):
            img_path = plt_settings["add_image"]["image_path"]
            analysis_root_folder = cfg["Analysis"]["analysis_root_folder"]
            file_is_valid, valid_file = is_file_valid_func(
                img_path, analysis_root_folder
            )
            if not file_is_valid:
                logger.error(
                    FileNotFoundError(
                        f"Invalid file name/path: {img_path}"
                    )
                )
                logger.error(
                    f"Please check the file name/path in the input file: {img_path}"
                )
                logger.error(
                    f"Program {Fore.RED}continues to run ...{Style.RESET_ALL}"
                )
                return

            transparency = plt_settings["add_image"]["transperancy"]
            r = plt_settings["add_image"]["r"]
            theta = plt_settings["add_image"]["theta_center"]

            img = Image.open(valid_file)

            im_array = np.array(img.convert("RGBA"))
            im_array[:, :, 3] = (im_array[:, :, 3].astype(float) * transparency).astype(
                np.uint8
            )

            ax = plt_properties.get("ax")
            if ax is None:
                logger.warning("Images are added to Matplotlib plots only")
                return

            # theta_center = theta
            theta_center = np.radians(theta)
            r_center = r
            zoom_factor = 0.5

            image_box = OffsetImage(im_array, zoom=zoom_factor)

            ab = AnnotationBbox(
                image_box, (theta_center, r_center), frameon=False, xycoords="polar"
            )

            ax.add_artist(ab)

    def add_image_to_xy_plot(self, cfg, plt_settings):
        plt_properties = None
        if "add_image" in cfg["settings"] and cfg["settings"]["add_image"].get(
            "flag", False
        ):
            img_path = plt_settings["add_image"]["image_path"]
            analysis_root_folder = cfg["Analysis"]["analysis_root_folder"]
            file_is_valid, valid_file = is_file_valid_func(
                img_path, analysis_root_folder
            )
            if not file_is_valid:
                logger.error(
                    FileNotFoundError(
                        f"Invalid file name/path: {img_path}"
                    )
                )
                logger.error(
                    f"Please check the file name/path in the input file: {img_path}"
                )
                logger.error(
                    f"Program {Fore.RED}continues to run ...{Style.RESET_ALL}"
                )
                return plt_properties

            transparency = plt_settings["add_image"]["transperancy"]
            x = plt_settings["add_image"]["x"]
            y = plt_settings["add_image"]["y"]
            img = Image.open(valid_file)

            fig, ax = plt.subplots()
            # ax = plt_properties['ax']

            image_extent = [x["min"], x["max"], y["min"], y["max"]]
            # image_extent = [-2, 1, -2, 1]

            # Add the image to the plot
            # ax.imshow(img, extent=image_extent, alpha=transparency, zorder=-1)
            ax.imshow(
                img, aspect="auto", extent=image_extent, alpha=transparency, zorder=-1
            )

            plt_properties = {"fig": fig, "ax": ax, "plt": plt}
        else:
            logger.debug("add_image data is not available")

        return plt_properties

    def get_curve_labels(self, label, curve_count, first_number):
        """Return one legend label per curve of a group.

        Args:
            label: Text for the group, a list with one label per curve, or None.
            curve_count: Number of curves in the group.
            first_number: Number used for the first curve when there is no label.
        """
        if isinstance(label, list) and len(label) == curve_count:
            return list(label)
        if not label:
            return [f"Series {first_number + i}" for i in range(curve_count)]
        if curve_count == 1:
            return [label]
        return [f"{label}, {i + 1}" for i in range(curve_count)]

    def get_plot_properties_for_df(self, cfg, df):
        plot_count_dict = self.get_plot_count_array_for_df(cfg)
        cfg["settings"]["color"] = self.get_plot_colors_for_df(plot_count_dict, cfg)
        cfg["settings"]["linestyle"] = self.get_plot_linestyle_for_df(
            cfg, plot_count_dict
        )
        cfg["settings"]["markerprops"] = self.get_plot_markerprops_for_df(
            cfg, plot_count_dict
        )
        cfg["settings"]["alpha"] = self.get_plot_alpha_for_df(cfg, plot_count_dict)

        return cfg

    def get_plot_count_array_for_df(self, cfg):
        if "xy" in cfg["settings"]["type"]:
            x_count_array = []
            y_count_array = []
            plot_count_array = []
            for group_cfg in cfg["data"]["groups"]:
                if "columns" in group_cfg:
                    x_count = len(group_cfg["columns"]["x"])
                    y_count = len(group_cfg["columns"]["y"])
                else:
                    x_count = len(group_cfg["x"])
                    y_count = len(group_cfg["y"])

                x_count_array.append(x_count)
                y_count_array.append(y_count)

                plot_count_array.append(x_count * y_count)

            plot_count_dict = {
                "x_count_array": x_count_array,
                "y_count_array": y_count_array,
                "plot_count_array": plot_count_array,
            }

        elif "polar" in cfg["settings"]["type"]:
            theta_count_array = []
            r_count_array = []
            plot_count_array = []
            if "groups" in cfg["data"]:
                groups = cfg["data"]["groups"]
            else:
                groups = [{"theta": cfg["data"]["theta"], "r": cfg["data"]["r"]}]
            for group_cfg in groups:
                if "columns" in group_cfg:
                    theta_count = len(group_cfg["columns"]["theta"])
                    r_count = len(group_cfg["columns"]["r"])
                else:
                    theta_count = len(group_cfg["theta"])
                    r_count = len(group_cfg["r"])

                theta_count_array.append(theta_count)
                r_count_array.append(r_count)

                plot_count_array.append(theta_count * r_count)

            plot_count_dict = {
                "theta_count_array": theta_count_array,
                "r_count_array": r_count_array,
                "plot_count_array": plot_count_array,
            }

        return plot_count_dict

    def _styles_are_paired(self, cfg):
        """Return whether the groups share colours and differ in line style.

        ``pairs: false`` gives every curve its own colour and one line style.
        """
        return bool(cfg["settings"].get("pairs", True))

    def _repeat_per_curve(self, styles, plot_count_dict):
        """Give every curve of group i the style i, starting again when they run out."""
        result = []
        for plot_count, style in zip(plot_count_dict["plot_count_array"], cycle(styles)):
            result.extend([style] * plot_count)
        return result

    def get_plot_colors_for_df(self, plot_count_dict, cfg, key="color"):
        plot_count_array = plot_count_dict["plot_count_array"]
        if self._styles_are_paired(cfg):
            count = max(plot_count_array, default=0)
        else:
            count = sum(plot_count_array)

        colors = list(islice(cycle(self.get_colors(set="single", n=count)), count))
        if self._styles_are_paired(cfg):
            colors = [
                color
                for plot_count in plot_count_array
                for color in colors[:plot_count]
            ]

        return colors

    def get_plot_linestyle_for_df(self, cfg, plot_count_dict, key="linestyle"):
        linestyles = ["-", "--", "-.", ":"]
        if not self._styles_are_paired(cfg):
            linestyles = linestyles[:1]

        return self._repeat_per_curve(linestyles, plot_count_dict)

    def get_plot_markerprops_for_df(self, cfg, plot_count_dict, key="marker"):
        markers = ["o", "v", "^", "<", ">", "8", "s", "p", "*", "h", "H", "D", "d"]
        markers += ["P", "X"]
        markerprops = [{"marker": marker, "markersize": 2} for marker in markers]
        if not self._styles_are_paired(cfg):
            markerprops = [{"marker": None, "markersize": None}]

        return [
            dict(props) for props in self._repeat_per_curve(markerprops, plot_count_dict)
        ]

    def get_plot_alpha_for_df(self, cfg, plot_count_dict, key="alpha"):
        alphas = [round(1 - n * 0.05, 2) for n in range(0, 20)]
        if not self._styles_are_paired(cfg):
            alphas = alphas[:1]

        return self._repeat_per_curve(alphas, plot_count_dict)
