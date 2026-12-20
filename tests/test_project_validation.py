import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pyvista as pv

from main import main
from modules.filemanager.filemanager import asset_schema_validation_message, checkoutputdir, loadassets


class ProjectValidationTests(unittest.TestCase):
    def test_pyvista_and_panel_can_be_imported_in_order(self):
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                "import pyvista; import panel; print('ok', panel.__version__)",
            ],
            cwd=str(Path(__file__).resolve().parents[1]),
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertIn("ok", result.stdout)

    def test_dearpygui_is_not_a_runtime_dependency(self):
        requirements = Path("requirements.txt").read_text(encoding="utf-8")
        self.assertNotIn("dearpygui", requirements.lower())

    def test_asset_schema_validation_message_reports_matching_columns(self):
        asset_data = pd.DataFrame(columns=[
            "INDEX", "NAME", "ROW", "RACK", "RACK_UNIT", "MODELNO", "SNMP",
            "SIZE", "POWERLOAD", "AIRFLOW DIRECTION", "FUNCTION",
        ])

        self.assertEqual(asset_schema_validation_message(asset_data), "Schema validation PASSED")

    def test_asset_schema_validation_message_reports_mismatched_columns(self):
        asset_data = pd.DataFrame(columns=["NAME", "ROW"])

        self.assertEqual(asset_schema_validation_message(asset_data), "Schema validation FAILED")

    def test_loadassets_sorts_by_row_rack_and_descending_rack_unit(self):
        asset_data = pd.DataFrame(
            [
                {"ROW": 2, "RACK": "RACK-01", "RACK_UNIT": 1, "MODELNO": "MODEL"},
                {"ROW": 1, "RACK": "RACK-02", "RACK_UNIT": 2, "MODELNO": "MODEL"},
                {"ROW": 1, "RACK": "RACK-01", "RACK_UNIT": 3, "MODELNO": "MODEL"},
                {"ROW": 1, "RACK": "RACK-02", "RACK_UNIT": 10, "MODELNO": "MODEL"},
                {"ROW": 1, "RACK": "RACK-01", "RACK_UNIT": 40, "MODELNO": "MODEL"},
            ]
        )
        model_data = pd.DataFrame(columns=["MODELNO", "POWERLOAD", "AIRFLOW DIRECTION", "FUNCTION"])

        with patch(
            "modules.filemanager.filemanager.pd.read_csv",
            side_effect=[asset_data, model_data],
        ):
            sorted_data = loadassets("assets.csv", "model_details.csv")

        assert sorted_data is not None
        self.assertEqual(
            list(sorted_data[["ROW", "RACK", "RACK_UNIT"]].itertuples(index=False, name=None)),
            [
                (1, "RACK-01", 40),
                (1, "RACK-01", 3),
                (1, "RACK-02", 10),
                (1, "RACK-02", 2),
                (2, "RACK-01", 1),
            ],
        )

    def test_loadassets_joins_model_details_by_modelno(self):
        asset_data = pd.DataFrame(
            [
                {"NAME": "Asset 1", "ROW": 1, "RACK": "A01", "RACK_UNIT": 1, "MODELNO": "R670"},
                {"NAME": "Asset 2", "ROW": 1, "RACK": "A01", "RACK_UNIT": 2, "MODELNO": "UNKNOWN"},
            ]
        )
        model_data = pd.DataFrame(
            [
                {
                    "MODELNO": "R670",
                    "POWERLOAD": 450,
                    "AIRFLOW": "Front",
                    "DIRECTION": "Rear",
                    "FUNCTION": "Compute",
                }
            ]
        )

        with patch(
            "modules.filemanager.filemanager.pd.read_csv",
            side_effect=[asset_data, model_data],
        ):
            joined_data = loadassets("assets.csv", "model_details.csv")

        assert joined_data is not None
        self.assertEqual(joined_data.loc[0, "POWERLOAD"], 450)
        self.assertEqual(joined_data.loc[0, "AIRFLOW"], "Front")
        self.assertEqual(joined_data.loc[0, "DIRECTION"], "Rear")
        self.assertTrue(pd.isna(joined_data.loc[1, "POWERLOAD"]))

    def test_checkoutputdir_creates_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            output_dir = Path(tmp) / "nested" / "output"
            created_dir = checkoutputdir(output_dir)
            self.assertTrue(created_dir.exists())
            self.assertTrue(created_dir.is_dir())

    def test_main_starts_interface_after_checking_output_directory(self):
        with patch("main.checkoutputdir") as mock_check, patch("main.run_interface") as mock_interface:
            main()

        mock_check.assert_called_once()
        mock_interface.assert_called_once_with()

    def test_run_interface_serves_the_main_page_once(self):
        from modules.interface.interface import run_interface

        page = MagicMock()
        with patch("modules.interface.interface.create_main_layout", return_value=page), patch(
            "modules.interface.interface.serve_layout"
        ) as mock_serve:
            mock_serve.return_value = MagicMock()
            run_interface()

        mock_serve.assert_called_once_with(page, threaded=True)
        mock_serve.return_value.join.assert_called_once_with()

    def test_run_interface_stops_server_when_page_session_is_destroyed(self):
        from modules.interface.interface import run_interface

        page = MagicMock()
        server_thread = MagicMock()
        session_destroyed = None

        def register_session_destroyed(callback):
            nonlocal session_destroyed
            session_destroyed = callback

        with patch("modules.interface.interface.create_main_layout", return_value=page), patch(
            "modules.interface.interface.pn.state.on_session_destroyed",
            side_effect=register_session_destroyed,
        ), patch("modules.interface.interface.serve_layout", return_value=server_thread):
            run_interface()

        self.assertIsNotNone(session_destroyed)
        session_destroyed(MagicMock())
        server_thread.stop.assert_called_once_with()
        server_thread.join.assert_called_once_with()

    def test_main_page_has_three_browser_upload_controls(self):
        import panel as pn

        from modules.interface.interface import create_main_layout

        page = create_main_layout()

        self.assertIsInstance(page, pn.Column)
        self.assertEqual(len(page.select(pn.widgets.FileInput)), 3)
        input_files_section = page.objects[2]
        visualization = page.objects[4]
        self.assertIsInstance(input_files_section, pn.Column)
        self.assertEqual(input_files_section.objects[0].object, "## Input files")
        self.assertTrue(input_files_section.visible)
        self.assertFalse(visualization.visible)
        self.assertEqual(visualization.objects, [])

    def test_configuration_is_at_the_top_and_starts_collapsed(self):
        import panel as pn

        from modules.interface.interface import create_main_layout

        page = create_main_layout()
        configuration_section = page.objects[1]
        accordion = page.select(pn.Accordion)[0]

        self.assertIsInstance(configuration_section, pn.Column)
        self.assertEqual(configuration_section.objects[0].object, "## Configuration")
        self.assertTrue(configuration_section.visible)
        self.assertEqual(accordion.active, [])

    def test_configuration_hides_after_files_are_loaded_and_returns_when_cleared(self):
        import panel as pn

        from modules.interface.interface import create_main_layout

        with patch("modules.interface.interface.loadroom", return_value={"room": {}}), patch(
            "modules.interface.interface.loadassets",
            return_value=pd.DataFrame(columns=[
                "INDEX", "NAME", "ROW", "RACK", "RACK_UNIT", "MODELNO", "SNMP",
                "SIZE", "POWERLOAD", "AIRFLOW DIRECTION", "FUNCTION",
            ]),
        ), patch("modules.interface.interface.build_scene", return_value=MagicMock(close=MagicMock())), patch(
            "modules.interface.interface.build_data_layout",
            return_value=MagicMock(),
        ), patch("modules.interface.interface.pn.state.add_periodic_callback") as add_timeout:
            page = create_main_layout()
            configuration_section = page.objects[1]
            input_files_section = page.objects[2]
            status = page.objects[3]
            uploads = page.select(pn.widgets.FileInput)
            room_upload, asset_upload, model_upload = uploads

            self.assertTrue(input_files_section.visible)
            room_upload.value = b"room"
            asset_upload.value = b"assets"
            self.assertTrue(configuration_section.visible)
            self.assertTrue(input_files_section.visible)
            visualization = page.objects[4]
            self.assertFalse(visualization.visible)
            model_upload.value = b"models"
            self.assertFalse(configuration_section.visible)
            self.assertFalse(input_files_section.visible)
            self.assertTrue(visualization.visible)
            self.assertFalse(status.visible)
            add_timeout.assert_called_once()
            self.assertEqual(add_timeout.call_args.kwargs["period"], 5000)
            self.assertEqual(add_timeout.call_args.kwargs["count"], 1)

            model_upload.value = None
            self.assertTrue(configuration_section.visible)
            self.assertTrue(input_files_section.visible)
            self.assertFalse(visualization.visible)

    def test_imported_asset_snmp_community_uses_room_name(self):
        import panel as pn

        from modules.interface.interface import create_main_layout

        asset_data = pd.DataFrame(
            [{
                "INDEX": 1,
                "NAME": "Asset 1",
                "ROW": "A",
                "RACK": "A01",
                "RACK_UNIT": 1,
                "MODELNO": "R670",
                "SNMP": "context-7",
                "SIZE": 1,
                "POWERLOAD": 450,
                "AIRFLOW DIRECTION": "Front-to-Rear",
                "FUNCTION": "Compute",
            }]
        )
        with patch(
            "modules.interface.interface.loadroom",
            return_value={"room": {"name": "SampleColo-01"}},
        ), patch("modules.interface.interface.loadassets", return_value=asset_data), patch(
            "modules.interface.interface.build_scene",
            return_value=MagicMock(close=MagicMock()),
        ), patch(
            "modules.interface.interface.build_data_layout",
            return_value=MagicMock(),
        ) as build_data_layout, patch(
            "modules.interface.interface.pn.state.add_periodic_callback"
        ):
            page = create_main_layout()
            room_upload, asset_upload, model_upload = page.select(pn.widgets.FileInput)
            asset_upload.value = b"assets"
            model_upload.value = b"models"
            room_upload.value = b"room"

        rendered_assets = build_data_layout.call_args.args[0]
        self.assertEqual(rendered_assets.loc[0, "SNMP"], "context-7")
        self.assertEqual(rendered_assets.loc[0, "SNMP_COMMUNITY"], "SampleColo-01")

    def test_inventory_view_hides_snmp_community_column(self):
        from modules.datadisplay import build_data_layout
        from modules.display.display import build_scene

        asset_data = pd.DataFrame(
            [{
                "NAME": "Asset 1",
                "ROW": "A",
                "RACK": "A01",
                "RACK_UNIT": 1,
                "MODELNO": "R670",
                "SNMP": "context-7",
                "SNMP_COMMUNITY": "SampleColo-01",
                "SIZE": 1,
                "POWERLOAD": 450,
                "FUNCTION": "Compute",
            }]
        )
        plotter = build_scene(asset_data)
        try:
            layout = build_data_layout(asset_data, plotter)
            inventory = layout[1].objects[1].objects[0].objects[2]
            self.assertNotIn("SNMP_COMMUNITY", inventory.value.columns)
        finally:
            plotter.close()

    def test_asset_success_confirmation_hides_after_five_seconds(self):
        import panel as pn

        from modules.interface.interface import create_main_layout

        timeout_callbacks = []
        with patch(
            "modules.interface.interface.loadassets",
            return_value=pd.DataFrame(columns=[
                "INDEX", "NAME", "ROW", "RACK", "RACK_UNIT", "MODELNO", "SNMP",
                "SIZE", "POWERLOAD", "AIRFLOW DIRECTION", "FUNCTION",
            ]),
        ), patch(
            "modules.interface.interface.pn.state.add_periodic_callback",
            side_effect=lambda callback, **_kwargs: timeout_callbacks.append(callback),
        ):
            page = create_main_layout()
            status = page.objects[3]
            _, asset_upload, model_upload = page.select(pn.widgets.FileInput)

            asset_upload.value = b"assets"
            model_upload.value = b"models"

            self.assertTrue(status.visible)
            self.assertEqual(len(timeout_callbacks), 1)
            timeout_callbacks[0]()
            self.assertFalse(status.visible)

    def test_loadroom_accepts_uploaded_yaml_bytes(self):
        from modules.filemanager.filemanager import loadroom

        room_layout = loadroom(b"room:\n  width: 20\n  length: 12\n  height: 3\n")

        self.assertEqual(room_layout["room"]["width"], 20)

    def test_loadassets_accepts_uploaded_csv_bytes(self):
        asset_csv = b"ROW,RACK,RACK_UNIT,MODELNO,SNMP\n1,A01,2,R670,context-7\n"
        model_csv = b"MODELNO,POWERLOAD\nR670,450\n"

        joined_data = loadassets(asset_csv, model_csv)

        self.assertEqual(joined_data.loc[0, "POWERLOAD"], 450)
        self.assertEqual(joined_data.loc[0, "RACK"], "A01")
        self.assertEqual(joined_data.loc[0, "SNMP"], "context-7")

    def test_sample_asset_csv_matches_the_import_schema(self):
        project_root = Path(__file__).resolve().parents[1]
        asset_data = loadassets(
            project_root / "data" / "sample_input" / "asset_data.csv",
            project_root / "data" / "sample_input" / "model_details.csv",
        )

        self.assertIsNotNone(asset_data)
        self.assertEqual(asset_schema_validation_message(asset_data), "Schema validation PASSED")
        self.assertEqual(asset_data["SNMP"].nunique(), 61)

    def test_function_colors_use_live_configuration(self):
        from modules.display.display import _function_colors

        asset_data = pd.DataFrame({"FUNCTION": ["Compute", "Unclassified"]})
        with patch("config.FUNCTION_COLORS", {"Compute": "#010203", "Other": "#040506"}), patch(
            "config.FUNCTION_COLOR_SATURATION",
            0.1,
        ):
            colors = _function_colors(asset_data)

        self.assertEqual(colors["Compute"], "#010203")
        self.assertNotEqual(colors["Unclassified"], "#040506")

    def test_build_scene_accepts_valid_asset_dataframe(self):
        asset_data = pd.DataFrame(
            [
                {"NAME": "ASSET-001", "ROW": 1, "RACK": "RACK-01", "RACK_UNIT": 1, "SIZE": 1},
                {"NAME": "ASSET-002", "ROW": 1, "RACK": "RACK-01", "RACK_UNIT": 2, "SIZE": 2},
            ]
        )

        from modules.display.display import build_scene

        plotter = build_scene(asset_data)
        self.assertIsNotNone(plotter)

    def test_build_scene_adds_row_and_rack_labels_for_panel_vtk(self):
        asset_data = pd.DataFrame(
            [
                {"NAME": "ASSET-001", "ROW": "A", "RACK": "A01", "RACK_UNIT": 1, "SIZE": 1},
                {"NAME": "ASSET-002", "ROW": "A", "RACK": "A02", "RACK_UNIT": 1, "SIZE": 1},
                {"NAME": "ASSET-003", "ROW": "B", "RACK": "B01", "RACK_UNIT": 1, "SIZE": 1},
            ]
        )

        from bokeh.document import Document
        from modules.datadisplay import build_data_layout
        from modules.display.display import build_scene

        plotter = build_scene(asset_data)
        try:
            self.assertEqual(
                [name for name in plotter.actors if name.startswith("_ict_row_label_")],
                ["_ict_row_label_0", "_ict_row_label_1"],
            )
            self.assertEqual(
                [name for name in plotter.actors if name.startswith("_ict_rack_label_")],
                ["_ict_rack_label_0", "_ict_rack_label_1", "_ict_rack_label_2"],
            )
            layout = build_data_layout(asset_data, plotter)
            self.assertIs(layout[0][0].object, plotter.ren_win)
            self.assertEqual(layout[0][1].styles["position"], "absolute")
            self.assertIsNotNone(layout[0].get_root(Document()))
        finally:
            plotter.close()

    def test_build_scene_flips_row_and_rack_labels_vertically(self):
        asset_data = pd.DataFrame(
            [
                {"NAME": "ASSET-001", "ROW": "A", "RACK": "A01", "RACK_UNIT": 1, "SIZE": 1},
                {"NAME": "ASSET-002", "ROW": "B", "RACK": "B01", "RACK_UNIT": 1, "SIZE": 1},
            ]
        )

        from modules.display.display import build_scene

        original_text3d = pv.Text3D
        labels = []

        def capture_text3d(*args, **kwargs):
            label = original_text3d(*args, **kwargs)
            labels.append((label, label.points.copy(), label.center))
            return label

        with patch("modules.display.display.pv.Text3D", new=capture_text3d):
            plotter = build_scene(asset_data)

        try:
            self.assertEqual(len(labels), 4)
            for label, original_points, original_center in labels:
                centered_original = original_points - original_center
                centered_label = label.points - label.center
                np.testing.assert_allclose(
                    centered_label[:, 0], -centered_original[:, 0], atol=1e-6
                )
                np.testing.assert_allclose(
                    centered_label[:, 1], -centered_original[:, 1], atol=1e-6
                )
                np.testing.assert_allclose(
                    centered_label[:, 2], centered_original[:, 2], atol=1e-6
                )
        finally:
            plotter.close()

    def test_build_scene_places_row_labels_on_opposite_side_of_rows(self):
        asset_data = pd.DataFrame(
            [
                {"NAME": "ASSET-001", "ROW": "A", "RACK": "A01", "RACK_UNIT": 1, "SIZE": 1},
                {"NAME": "ASSET-002", "ROW": "B", "RACK": "B01", "RACK_UNIT": 1, "SIZE": 1},
            ]
        )

        from modules.display.display import build_scene

        original_text3d = pv.Text3D
        labels = []

        def capture_text3d(*args, **kwargs):
            label = original_text3d(*args, **kwargs)
            labels.append(label)
            return label

        with patch("modules.display.display.pv.Text3D", new=capture_text3d):
            plotter = build_scene(asset_data)

        try:
            self.assertAlmostEqual(labels[0].center[1], 0.7)
            self.assertAlmostEqual(labels[1].center[1], 2.7)
        finally:
            plotter.close()

    def test_build_scene_colors_devices_by_function(self):
        asset_data = pd.DataFrame(
            [
                {"NAME": "ASSET-001", "ROW": 1, "RACK": "RACK-01", "RACK_UNIT": 1, "SIZE": 1, "FUNCTION": "Compute"},
                {"NAME": "ASSET-002", "ROW": 1, "RACK": "RACK-01", "RACK_UNIT": 2, "SIZE": 1, "FUNCTION": "Storage"},
                {"NAME": "ASSET-003", "ROW": 1, "RACK": "RACK-01", "RACK_UNIT": 3, "SIZE": 1, "FUNCTION": "Compute"},
            ]
        )

        from modules.display.display import build_scene

        mesh_colors = []
        add_mesh = pv.Plotter.add_mesh

        def capture_add_mesh(plotter, mesh, *args, **kwargs):
            mesh_colors.append(kwargs.get("color"))
            return add_mesh(plotter, mesh, *args, **kwargs)

        with patch.object(pv.Plotter, "add_mesh", new=capture_add_mesh):
            plotter = build_scene(asset_data)

        try:
            device_colors = mesh_colors[1:]
            self.assertEqual(device_colors[0], device_colors[2])
            self.assertNotEqual(device_colors[0], device_colors[1])
        finally:
            plotter.close()

    def test_build_data_layout_adds_fixed_legend_for_used_function_colors(self):
        import config

        asset_data = pd.DataFrame(
            [
                {"NAME": "ASSET-001", "ROW": 1, "RACK": "RACK-01", "RACK_UNIT": 1, "SIZE": 1, "FUNCTION": "Compute"},
                {"NAME": "ASSET-002", "ROW": 1, "RACK": "RACK-01", "RACK_UNIT": 2, "SIZE": 1, "FUNCTION": "Storage"},
                {"NAME": "ASSET-003", "ROW": 1, "RACK": "RACK-01", "RACK_UNIT": 3, "SIZE": 1, "FUNCTION": "Compute"},
                {"NAME": "ASSET-004", "ROW": 1, "RACK": "RACK-01", "RACK_UNIT": 4, "SIZE": 1, "FUNCTION": None},
            ]
        )

        from modules.datadisplay import build_data_layout
        from modules.display.display import build_scene

        plotter = build_scene(asset_data)

        try:
            layout = build_data_layout(asset_data, plotter)
            legend_html = layout[0][1].object

            self.assertIn(config.FUNCTION_COLORS["Compute"], legend_html)
            self.assertIn(config.FUNCTION_COLORS["Storage"], legend_html)
            self.assertIn(config.DEVICE_COLOR, legend_html)
            self.assertIn("Compute", legend_html)
            self.assertIn("Storage", legend_html)
            self.assertIn("Unspecified", legend_html)
            self.assertNotIn("Network", legend_html)
            self.assertNotIn("Other", legend_html)
            self.assertEqual(layout[0][1].styles["position"], "absolute")
            self.assertEqual(layout[0][1].styles["left"], "12px")
            self.assertEqual(layout[0][1].styles["bottom"], "48px")
            self.assertIn("background:transparent", legend_html)
            self.assertIn("font:14.4px sans-serif", legend_html)
            self.assertIn("width:13.2px", legend_html)
        finally:
            plotter.close()

    def test_build_scene_places_rack_rows_with_one_meter_aisle(self):
        asset_data = pd.DataFrame(
            [
                {"NAME": "ASSET-001", "ROW": 1, "RACK": "RACK-01", "RACK_UNIT": 1, "SIZE": 1},
                {"NAME": "ASSET-002", "ROW": 2, "RACK": "RACK-01", "RACK_UNIT": 1, "SIZE": 1},
            ]
        )

        from modules.display.display import build_scene

        with patch("modules.display.display.pv.Box", wraps=pv.Box) as mock_box:
            plotter = build_scene(asset_data)

        try:
            first_rack_bounds = mock_box.call_args_list[0].kwargs["bounds"]
            second_rack_bounds = mock_box.call_args_list[2].kwargs["bounds"]
            self.assertEqual(first_rack_bounds[2:4], (-0.5, 0.5))
            self.assertEqual(second_rack_bounds[2:4], (1.5, 2.5))
        finally:
            plotter.close()

    def test_build_scene_places_racks_three_millimeters_apart(self):
        asset_data = pd.DataFrame(
            [
                {"NAME": "ASSET-001", "ROW": 1, "RACK": "RACK-01", "RACK_UNIT": 1, "SIZE": 1},
                {"NAME": "ASSET-002", "ROW": 1, "RACK": "RACK-02", "RACK_UNIT": 1, "SIZE": 1},
            ]
        )

        from modules.display.display import build_scene

        with patch("modules.display.display.pv.Box", wraps=pv.Box) as mock_box:
            plotter = build_scene(asset_data)

        try:
            first_rack_bounds = mock_box.call_args_list[0].kwargs["bounds"]
            second_rack_bounds = mock_box.call_args_list[2].kwargs["bounds"]
            self.assertEqual(first_rack_bounds[:2], (-0.4, 0.4))
            rack_gap = second_rack_bounds[0] - first_rack_bounds[1]
            self.assertAlmostEqual(rack_gap, 0.003)
        finally:
            plotter.close()

    def test_build_scene_centers_rack_group_in_room(self):
        asset_data = pd.DataFrame(
            [
                {"NAME": "ASSET-001", "ROW": 1, "RACK": "RACK-01", "RACK_UNIT": 1, "SIZE": 1},
                {"NAME": "ASSET-002", "ROW": 1, "RACK": "RACK-02", "RACK_UNIT": 1, "SIZE": 1},
                {"NAME": "ASSET-003", "ROW": 2, "RACK": "RACK-01", "RACK_UNIT": 1, "SIZE": 1},
            ]
        )
        room_layout = {"room": {"width": 20, "length": 12, "height": 3}}

        from modules.display.display import build_scene

        with patch("modules.display.display.pv.Box", wraps=pv.Box) as mock_box:
            plotter = build_scene(asset_data, room_layout)

        try:
            rack_bounds = [call.kwargs["bounds"] for call in mock_box.call_args_list[::2]][:3]
            group_x_center = (min(bounds[0] for bounds in rack_bounds) + max(bounds[1] for bounds in rack_bounds)) / 2
            group_y_center = (min(bounds[2] for bounds in rack_bounds) + max(bounds[3] for bounds in rack_bounds)) / 2
            self.assertAlmostEqual(group_x_center, 10)
            self.assertAlmostEqual(group_y_center, 6)
        finally:
            plotter.close()

    def test_interface_has_no_dearpygui_dependency(self):
        interface_source = Path("modules/interface/interface.py").read_text(encoding="utf-8")

        self.assertNotIn("dearpygui", interface_source.lower())
        self.assertIn("pn.widgets.FileInput", interface_source)

    def test_build_scene_has_no_information_or_axis_labels(self):
        asset_data = pd.DataFrame(
            [
                {"NAME": "ASSET-001", "ROW": 1, "RACK": "RACK-01", "RACK_UNIT": 1, "SIZE": 1},
                {"NAME": "ASSET-002", "ROW": 1, "RACK": "RACK-01", "RACK_UNIT": 2, "SIZE": 2},
            ]
        )

        from modules.display.display import build_scene

        with patch.object(pv.Plotter, "add_text") as mock_add_text, patch.object(pv.Plotter, "add_axes") as mock_add_axes:
            build_scene(asset_data)

        mock_add_text.assert_not_called()
        mock_add_axes.assert_not_called()

    def test_data_figure_contains_inventory_and_visualizations(self):
        from modules.datadisplay import build_data_figure
        import plotly.graph_objects as go

        asset_data = pd.DataFrame(
            [
                {
                    "INDEX": 1,
                    "NAME": "Server A",
                    "ROW": "A",
                    "RACK": "A01",
                    "RACK_UNIT": 1,
                    "MODELNO": "R670",
                    "AIRFLOW DIRECTION": "Front-to-Rear",
                    "FUNCTION": "Compute",
                    "POWERLOAD": 450,
                },
                {
                    "INDEX": 2,
                    "NAME": "Switch A",
                    "ROW": "A",
                    "RACK": "A01",
                    "RACK_UNIT": 2,
                    "MODELNO": "S5200",
                    "AIRFLOW DIRECTION": "Front-to-Rear",
                    "FUNCTION": "Network",
                    "POWERLOAD": 80,
                },
            ]
        )

        figure = build_data_figure(asset_data)

        self.assertIsInstance(figure, go.Figure)
        self.assertEqual(len(figure.data), 4)
        first_feed, second_feed = figure.data[:2]
        self.assertIsInstance(first_feed, go.Bar)
        self.assertEqual(first_feed.name, "Feed 1 powerload")
        self.assertEqual(list(first_feed.y), [265])
        self.assertEqual(first_feed.marker.color, "#1f77b4")
        self.assertEqual(list(first_feed.customdata), [["ROW", "A"]])
        self.assertEqual(second_feed.name, "Feed 2 powerload")
        self.assertEqual(list(second_feed.y), [265])
        self.assertEqual(second_feed.marker.color, "#d62728")
        self.assertEqual(figure.layout.barmode, "group")
        self.assertEqual(figure.data[2].name, "Feed 1 powerload")
        self.assertEqual(list(figure.data[2].y), [265])
        self.assertEqual(figure.data[2].marker.color, "#1f77b4")
        self.assertEqual(list(figure.data[2].customdata), [["RACK", "A01"]])
        self.assertEqual(figure.data[3].name, "Feed 2 powerload")
        self.assertEqual(list(figure.data[3].y), [265])
        self.assertEqual(figure.data[3].marker.color, "#d62728")
        self.assertTrue(figure.layout.yaxis.autorange)
        self.assertTrue(figure.layout.yaxis2.autorange)

    def test_data_figure_omits_total_feed_capacity_line_and_plots_individual_feeds(self):
        from modules.datadisplay import build_data_figure

        asset_data = pd.DataFrame(
            [
                {"NAME": "Server A", "ROW": "A", "RACK": "A01", "POWERLOAD": 450},
                {"NAME": "Server B", "ROW": "B", "RACK": "B01", "POWERLOAD": 250},
            ]
        )
        room_layout_data = {
            "power": {
                "feed_a_capacity": 1000,
                "feed_b_capacity": 2000,
            }
        }

        figure = build_data_figure(asset_data, room_layout_data)

        self.assertEqual(len(figure.data), 4)
        self.assertEqual(list(figure.data[0].x), ["A", "B"])
        self.assertEqual(list(figure.data[0].y), [225, 125])
        self.assertEqual(list(figure.data[1].y), [225, 125])
        self.assertEqual([trace.name for trace in figure.data], [
            "Feed 1 powerload",
            "Feed 2 powerload",
            "Feed 1 powerload",
            "Feed 2 powerload",
        ])
        self.assertEqual(list(figure.data[2].customdata), [["RACK", "A01"], ["RACK", "B01"]])

    def test_data_figure_sums_numbered_feed_capacities_and_plots_each_feed(self):
        from modules.datadisplay import build_data_figure

        asset_data = pd.DataFrame(
            [
                {"NAME": "Server A", "ROW": "A", "RACK": "A01", "POWERLOAD": 450},
                {"NAME": "Server B", "ROW": "B", "RACK": "B01", "POWERLOAD": 250},
            ]
        )
        room_layout_data = {
            "power": {
                "feed_a1_capacity": 40000,
                "feed_a2_capacity": 35000,
                "feed_b1_capacity": 30000,
                "feed_b2_capacity": 25000,
            }
        }

        figure = build_data_figure(asset_data, room_layout_data)

        self.assertEqual(list(figure.data[0].y), [225, 125])
        self.assertEqual(list(figure.data[1].y), [225, 125])
        first_feed_trace, second_feed_trace = figure.data[2:4]
        self.assertEqual(first_feed_trace.name, "Feed 1 capacity")
        self.assertEqual(list(first_feed_trace.y), [40000, 30000])
        self.assertEqual(first_feed_trace.line.color, "#d62728")
        self.assertEqual(first_feed_trace.line.dash, "dot")
        capacity_shapes = figure.layout.shapes
        row_domain = figure.layout.xaxis.domain
        self.assertEqual(len(capacity_shapes), 4)
        self.assertEqual(capacity_shapes[0].xref, "paper")
        self.assertEqual(capacity_shapes[0].yref, "y")
        self.assertAlmostEqual(capacity_shapes[0].x0, row_domain[0])
        self.assertAlmostEqual(capacity_shapes[1].x1, row_domain[1])
        self.assertTrue(all(shape.line.dash == "dot" for shape in capacity_shapes))
        self.assertEqual(second_feed_trace.name, "Feed 2 capacity")
        self.assertEqual(list(second_feed_trace.y), [35000, 25000])
        self.assertEqual(second_feed_trace.line.dash, "dot")
        self.assertEqual(figure.data[4].name, "Feed 1 powerload")
        self.assertEqual(figure.data[5].name, "Feed 2 powerload")

    def test_data_figure_plots_a1_and_b1_capacities_for_rows_with_two_powerloads(self):
        from modules.datadisplay import build_data_figure

        asset_data = pd.DataFrame(
            [
                {"NAME": "Server A", "ROW": "A", "RACK": "A01", "POWERLOAD": 450},
                {"NAME": "Switch A", "ROW": "A", "RACK": "A01", "POWERLOAD": 80},
                {"NAME": "Server B", "ROW": "B", "RACK": "B01", "POWERLOAD": 250},
            ]
        )
        room_layout_data = {
            "power": {
                "feed_a1_capacity": 40000,
                "feed_b1_capacity": 30000,
            }
        }

        figure = build_data_figure(asset_data, room_layout_data)

        self.assertEqual(list(figure.data[0].y), [265, 125])
        self.assertEqual(list(figure.data[1].y), [265, 125])
        a1_trace, b1_trace = figure.data[2:4]
        self.assertEqual(a1_trace.name, "A1 capacity")
        self.assertEqual(list(a1_trace.y), [40000, None])
        self.assertEqual(a1_trace.line.color, "#1f77b4")
        self.assertEqual(b1_trace.name, "B1 capacity")
        self.assertEqual(list(b1_trace.y), [30000, None])
        self.assertEqual(b1_trace.line.color, "#d62728")

    def test_data_figure_plots_numbered_feed_capacities_for_any_row_label(self):
        from modules.datadisplay import build_data_figure

        asset_data = pd.DataFrame(
            [
                {"NAME": "Server A", "ROW": "A", "RACK": "A01", "POWERLOAD": 450},
                {"NAME": "Switch A", "ROW": "A", "RACK": "A01", "POWERLOAD": 80},
                {"NAME": "Server C", "ROW": "C", "RACK": "C01", "POWERLOAD": 320},
            ]
        )
        room_layout_data = {
            "power": {
                "feed_a1_capacity": 40000,
                "feed_c1_capacity": 50000,
            }
        }

        figure = build_data_figure(asset_data, room_layout_data)

        self.assertEqual(list(figure.data[0].y), [265, 160])
        self.assertEqual(list(figure.data[1].y), [265, 160])
        trace_names = [trace.name for trace in figure.data[2:]]
        self.assertIn("A1 capacity", trace_names)
        self.assertIn("C1 capacity", trace_names)

    def test_data_figure_shows_rpdu_capacity_reference_line(self):
        from modules.datadisplay import build_data_figure

        asset_data = pd.DataFrame(
            [
                {"NAME": "Server A", "RACK": "A01", "POWERLOAD": 450},
                {"NAME": "Switch A", "RACK": "A01", "POWERLOAD": 80},
            ]
        )
        room_layout_data = {"power": {"rpdu_capacity": 14000}}

        figure = build_data_figure(asset_data, room_layout_data)

        self.assertEqual(len(figure.data), 4)
        self.assertEqual(figure.data[1].name, "Feed 1 powerload")
        self.assertEqual(figure.data[1].y, (265,))
        self.assertEqual(figure.data[2].name, "Feed 2 powerload")
        self.assertEqual(figure.data[2].y, (265,))
        self.assertEqual(figure.data[3].name, "RPDU limit")
        self.assertEqual(list(figure.data[3].y), [14000])

    def test_data_figure_redistributes_load_and_shows_rpdu_limit(self):
        from modules.datadisplay import build_data_figure

        asset_data = pd.DataFrame(
            [
                {"NAME": "Server A", "ROW": "A", "RACK": "A01", "POWERLOAD": 20000},
            ]
        )
        room_layout_data = {"power": {"rpdu_capacity": 14000}}

        figure = build_data_figure(asset_data, room_layout_data)

        self.assertEqual(list(figure.data[0].y), [10000])
        self.assertEqual(list(figure.data[1].y), [10000])
        self.assertEqual(figure.data[4].name, "RPDU limit")
        self.assertEqual(list(figure.data[4].y), [14000])

        figure = build_data_figure(
            asset_data,
            room_layout_data,
            row_feeds=(True, False),
            rack_feeds=(False, True),
        )

        self.assertEqual(list(figure.data[0].y), [20000])
        self.assertTrue(figure.data[0].visible)
        self.assertEqual(list(figure.data[1].y), [0])
        self.assertFalse(figure.data[1].visible)
        self.assertEqual(list(figure.data[2].y), [0])
        self.assertFalse(figure.data[2].visible)
        self.assertEqual(list(figure.data[3].y), [20000])
        self.assertTrue(figure.data[3].visible)
        self.assertEqual(figure.data[4].name, "RPDU limit")
        self.assertEqual(list(figure.data[4].y), [14000])
        self.assertEqual(figure.data[4].line.color, "#d62728")
        self.assertEqual(figure.data[4].line.dash, "dot")

    def test_room_summary_table_reports_capacity_load_and_future_cooling(self):
        from modules.datadisplay.datadisplay import _build_room_summary_table

        summary = _build_room_summary_table(
            pd.DataFrame({"POWERLOAD": [1200, 800, None]}),
            {
                "power": {
                    "feed_a1_capacity": 10000,
                    "feed_a2_capacity": 15000,
                    "feed_b1_capacity": 20000,
                    "rpdu_capacity": 5000,
                    "feed_c1_capacity": "invalid",
                }
            },
        )
        self.assertEqual(
            list(summary.value.itertuples(index=False, name=None)),
            [
                ("Total Room Capacity", "45,000 W"),
                ("Total Room Load", "2,000 W"),
                ("Required Cooling", "291.56 CFM"),
            ],
        )
        self.assertEqual(summary.margin, (24, 0, 8, 0))
        self.assertEqual(summary.widths, {"Metric": 240, "Value": 180})

    def test_room_summary_table_is_at_bottom_of_right_dashboard(self):
        import panel as pn

        from modules.datadisplay import build_data_layout
        from modules.display.display import build_scene

        asset_data = pd.DataFrame(
            [
                {
                    "NAME": "Server A",
                    "ROW": "A",
                    "RACK": "A01",
                    "RACK_UNIT": 1,
                    "SIZE": 1,
                    "POWERLOAD": 1200,
                }
            ]
        )
        plotter = build_scene(asset_data)
        try:
            layout = build_data_layout(asset_data, plotter)
            right_dashboard = layout[1][1][0]
            right_panel_header = layout[1][0]
            right_panel_selector = right_panel_header[0]
            refresh_button = right_panel_header[1]

            self.assertIn("VTK", type(layout[0][0]).__name__)
            self.assertEqual(len(layout[0]), 2)
            self.assertIsInstance(right_dashboard[0], pn.pane.Plotly)
            self.assertIsInstance(right_dashboard[2], pn.widgets.Tabulator)
            self.assertIsInstance(right_dashboard[3], pn.widgets.Tabulator)
            self.assertFalse(refresh_button.visible)
            right_panel_selector.value = "snmp"
            self.assertTrue(refresh_button.visible)
            right_panel_selector.value = "assets"
            self.assertFalse(refresh_button.visible)
        finally:
            plotter.close()

    def test_plotly_feed_controls_and_selection_highlight_matching_devices_and_racks(self):
        from modules.datadisplay import build_data_layout
        from modules.display.display import build_scene
        import panel as pn

        asset_data = pd.DataFrame(
            [
                {"NAME": "Server A", "ROW": "A", "RACK": "A01", "RACK_UNIT": 1, "SIZE": 1, "POWERLOAD": 20000},
                {"NAME": "Server B", "ROW": "A", "RACK": "A01", "RACK_UNIT": 2, "SIZE": 1, "POWERLOAD": 10000},
                {"NAME": "Server C", "ROW": "B", "RACK": "B01", "RACK_UNIT": 1, "SIZE": 1, "POWERLOAD": 8000},
            ]
        )
        plotter = build_scene(asset_data)
        try:
            layout = build_data_layout(
                asset_data, plotter, {"power": {"rpdu_capacity": 14000}}
            )
            self.assertIsInstance(layout, pn.Row)
            self.assertIn("VTK", type(layout[0][0]).__name__)
            self.assertIs(layout[0][0].object, plotter.ren_win)
            self.assertEqual(layout[0].styles["flex"], "1.2 1 0px")
            self.assertEqual(layout[0].styles["min-width"], "0")
            self.assertIsInstance(layout[1], pn.Column)
            self.assertEqual(layout[1].styles["flex"], "1 1 0px")
            self.assertEqual(layout[1].styles["min-width"], "0")
            right_panel_header = layout[1][0]
            right_panel_selector = right_panel_header[0]
            snmp_refresh_button = right_panel_header[1]
            right_panel_content = layout[1][1]
            self.assertIsInstance(right_panel_header, pn.Row)
            self.assertEqual(snmp_refresh_button.label, "Refresh SNMP devices")
            self.assertFalse(snmp_refresh_button.visible)
            self.assertIsInstance(right_panel_selector, pn.widgets.Select)
            self.assertEqual(right_panel_selector.value, "assets")
            self.assertEqual(right_panel_selector.styles, {})
            self.assertIsInstance(right_panel_content[0], pn.Column)
            asset_dashboard = right_panel_content[0]
            summary_table = asset_dashboard[3]
            plotly_pane = asset_dashboard[0]
            controls_row = asset_dashboard[1]
            feed_controls = controls_row[0]
            clear_button = controls_row[1]
            inventory = asset_dashboard[2]
            self.assertIsInstance(summary_table, pn.widgets.Tabulator)
            self.assertEqual(
                list(summary_table.value.itertuples(index=False, name=None)),
                [
                    ("Total Room Capacity", "0 W"),
                    ("Total Room Load", "38,000 W"),
                    ("Required Cooling", "5,539.62 CFM"),
                ],
            )
            self.assertIsInstance(plotly_pane, pn.pane.Plotly)
            self.assertIsInstance(layout[0], pn.Column)
            self.assertEqual(len(layout[0]), 2)
            self.assertIsInstance(feed_controls, pn.Column)
            self.assertIsInstance(controls_row, pn.Row)
            self.assertIs(controls_row[1], clear_button)
            self.assertEqual(clear_button.label, "Clear selection")
            self.assertEqual(clear_button.color, "primary")
            self.assertEqual(clear_button.width, 120)
            self.assertEqual(clear_button.height, 32)
            self.assertEqual(clear_button.margin, (8, 0, 0, 0))
            self.assertEqual(clear_button.styles["background"], "#2563eb")
            self.assertEqual(controls_row.align, "end")
            self.assertEqual(feed_controls[0].object, "Power feed toggle")
            self.assertEqual(len(feed_controls), 3)
            row_a_controls, row_b_controls = feed_controls[1:]
            self.assertEqual(row_a_controls[0].object, "**Row A**")
            self.assertEqual(row_b_controls[0].object, "**Row B**")
            feed_1, feed_2 = row_a_controls[1:]
            self.assertEqual(
                [control.name for control in (feed_1, feed_2)],
                ["Feed 1", "Feed 2"],
            )
            self.assertEqual(
                [control.name for control in row_b_controls[1:]],
                ["Feed 1", "Feed 2"],
            )
            self.assertEqual(feed_1.styles["color"], "#1f77b4")
            self.assertEqual(feed_2.styles["color"], "#d62728")
            right_panel_selector.value = "snmp"
            self.assertTrue(snmp_refresh_button.visible)
            self.assertEqual(
                right_panel_content[0][3].object.layout.title.text,
                "SNMP System Uptime",
            )
            right_panel_selector.value = "assets"
            self.assertFalse(snmp_refresh_button.visible)
            self.assertIs(right_panel_content[0], asset_dashboard)
            self.assertIsInstance(inventory, pn.widgets.Tabulator)
            self.assertEqual(len(layout.objects), 2)

            feed_1.value = False

            updated_figure = plotly_pane.object
            self.assertEqual(list(updated_figure.data[0].y), [0, 4000])
            self.assertTrue(updated_figure.data[0].visible)
            self.assertEqual(list(updated_figure.data[1].y), [30000, 4000])
            self.assertTrue(updated_figure.data[1].visible)
            self.assertEqual(list(updated_figure.data[2].y), [0, 4000])
            self.assertTrue(updated_figure.data[2].visible)
            self.assertEqual(list(updated_figure.data[3].y), [30000, 4000])
            self.assertEqual(updated_figure.data[4].name, "RPDU limit")

            plotly_pane.click_data = {"points": [{"customdata": ["ROW", "A"]}]}

            self.assertEqual(plotter.actors["_ict_device_0"].prop.color.hex_rgba[:7], "#fff176")
            self.assertEqual(plotter.actors["_ict_device_1"].prop.color.hex_rgba[:7], "#fff176")
            self.assertNotEqual(plotter.actors["_ict_device_2"].prop.color.hex_rgba[:7], "#fff176")
            self.assertEqual(plotter.actors["_ict_rack_0"].prop.color.hex_rgba[:7], "#26c6da")
            self.assertEqual(inventory.selection, [0, 1])

            plotly_pane.click_data = {"points": [{"customdata": ["RACK", "B01"]}]}

            self.assertNotEqual(plotter.actors["_ict_device_0"].prop.color.hex_rgba[:7], "#fff176")
            self.assertEqual(plotter.actors["_ict_device_2"].prop.color.hex_rgba[:7], "#fff176")
            self.assertEqual(plotter.actors["_ict_rack_1"].prop.color.hex_rgba[:7], "#26c6da")
            self.assertEqual(inventory.selection, [2])

            inventory.selection = [0]

            self.assertEqual(plotter.actors["_ict_device_0"].prop.color.hex_rgba[:7], "#fff176")
            self.assertNotEqual(plotter.actors["_ict_device_2"].prop.color.hex_rgba[:7], "#fff176")
            self.assertEqual(plotter.actors["_ict_rack_0"].prop.color.hex_rgba[:7], "#26c6da")

            feed_2_row_b = row_b_controls[2]
            feed_2_row_b.value = False
            clear_button.clicks += 1

            self.assertEqual(inventory.selection, [])
            self.assertNotEqual(plotter.actors["_ict_device_0"].prop.color.hex_rgba[:7], "#fff176")
            self.assertNotEqual(plotter.actors["_ict_rack_0"].prop.color.hex_rgba[:7], "#26c6da")
            self.assertTrue(all(
                feed_control.value
                for controls in (row_a_controls, row_b_controls)
                for feed_control in controls[1:]
            ))
            reset_figure = plotly_pane.object
            self.assertEqual(list(reset_figure.data[0].y), [15000, 4000])
            self.assertEqual(list(reset_figure.data[1].y), [15000, 4000])
            self.assertEqual(list(reset_figure.data[2].y), [15000, 4000])
            self.assertEqual(list(reset_figure.data[3].y), [15000, 4000])
        finally:
            plotter.close()

    def test_snmpdisplay_builds_uptime_chart_and_poll_panel(self):
        from datetime import datetime, timezone

        import panel as pn
        import plotly.graph_objects as go

        from modules.snmpdisplay import (
            build_snmp_figure,
            build_snmp_layout,
            build_snmp_power_figure,
        )

        timestamp = datetime(2026, 10, 9, tzinfo=timezone.utc)
        figure = build_snmp_figure([
            {
                "Host": "server-01",
                "Timestamp": timestamp,
                "Uptime (seconds)": 120,
                "Status": "OK",
            },
            {
                "Host": "server-02",
                "Timestamp": timestamp,
                "Uptime (seconds)": None,
                "Status": "timeout",
            },
        ])
        power_figure = build_snmp_power_figure([
            {
                "Host": "server-01",
                "Timestamp": timestamp,
                "Power": 225,
                "Status": "OK",
            },
            {
                "Host": "server-02",
                "Timestamp": timestamp,
                "Power": 300,
                "Status": "timeout",
            },
        ])
        empty_power_figure = build_snmp_power_figure()
        layout = build_snmp_layout(pd.DataFrame([
            {"SNMP": "server-01", "SNMP_COMMUNITY": "SampleColo-01"},
        ]))

        self.assertIsInstance(figure, go.Figure)
        self.assertEqual(figure.layout.title.text, "SNMP System Uptime")
        self.assertEqual(figure.data[0].name, "server-01")
        self.assertEqual(list(figure.data[0].y), [120])
        self.assertEqual(figure.layout.yaxis.title.text, "Uptime (seconds)")
        self.assertEqual(power_figure.layout.title.text, "SNMP System Power")
        self.assertEqual(power_figure.layout.yaxis.title.text, "Power (W)")
        self.assertEqual(power_figure.data[0].name, "server-01")
        self.assertEqual(list(power_figure.data[0].y), [225])
        self.assertIn("system power", empty_power_figure.layout.annotations[0].text)
        self.assertIsInstance(layout, pn.Column)
        self.assertEqual(len(layout), 6)
        self.assertIsInstance(layout[1], pn.pane.Alert)
        self.assertIsInstance(layout[2], pn.widgets.Button)
        self.assertEqual(layout[2].label, "Refresh SNMP devices")
        self.assertTrue(layout[2].visible)
        self.assertIsInstance(layout[3], pn.widgets.Tabulator)
        self.assertEqual(
            list(layout[3].value.columns),
            [
                "Host",
                "Status",
                "Temperature",
                "Power",
                "Uptime",
                "Description",
                "Serial",
            ],
        )
        self.assertTrue(layout[3].show_index)
        self.assertEqual(
            layout[3].widths,
            {"Description": 150, "Serial": 100},
        )
        self.assertIsInstance(layout[4], pn.pane.Plotly)
        self.assertEqual(layout[4].object.layout.title.text, "SNMP System Temperature")
        self.assertIsInstance(layout[5], pn.pane.Plotly)
        self.assertEqual(layout[5].object.layout.title.text, "SNMP System Power")

    def test_snmp_results_format_uptime_and_power_without_timestamp_column(self):
        from unittest.mock import AsyncMock

        from modules.snmpdisplay import build_snmp_layout

        class ImmediateThread:
            def __init__(self, target, daemon):
                self.target = target
                self.daemon = daemon

            def start(self):
                self.target()

        rows = [
            {
                "Host": "server-01",
                "Status": "OK",
                "Temperature (°C)": 35,
                "Temperature": 35,
                "Power": 225,
                "Uptime (seconds)": 3723,
            },
            {
                "Host": "server-02",
                "Status": "OK",
                "Temperature (°C)": None,
                "Temperature": 41,
                "Power": 300,
                "Uptime (seconds)": 120,
            },
            {
                "Host": "server-03",
                "Status": "OK",
                "Temperature (°C)": None,
                "Temperature": None,
                "Uptime (seconds)": 60,
            },
        ]
        layout = build_snmp_layout(pd.DataFrame([{
            "SNMP": "server-01",
            "SNMP_COMMUNITY": "SampleColo-01",
        }, {
            "SNMP": "server-02",
            "SNMP_COMMUNITY": "SampleColo-01",
        }, {
            "SNMP": "server-03",
            "SNMP_COMMUNITY": "SampleColo-01",
        }]))

        with patch(
            "modules.snmpdisplay.snmpdisplay.poll_snmp_assets",
            new_callable=AsyncMock,
            return_value=rows,
        ), patch(
            "modules.snmpdisplay.snmpdisplay.threading.Thread",
            ImmediateThread,
        ):
            layout[2].clicks += 1

        self.assertTrue(layout[2].visible)
        displayed_rows = layout[3].value
        displayed_row = displayed_rows.iloc[0]
        self.assertEqual(displayed_row["Uptime"], "1h 2m")
        self.assertEqual(list(displayed_rows["Temperature"]), [35, 41, "N/A"])
        self.assertEqual(list(displayed_rows["Power"]), [225, 300, "N/A"])
        self.assertNotIn("Timestamp", displayed_rows.columns)
        self.assertEqual(rows[0]["Uptime (seconds)"], 3723)

    def test_snmp_view_updates_device_colors_legend_and_polling_state(self):
        import config
        import panel as pn

        from modules.datadisplay import datadisplay
        from modules.display.display import build_scene

        asset_data = pd.DataFrame([
            {
                "NAME": "Server A",
                "ROW": "A",
                "RACK": "A01",
                "RACK_UNIT": 1,
                "SIZE": 1,
                "FUNCTION": "Compute",
                "SNMP": "server-a",
                "SNMP_COMMUNITY": "SampleColo",
            },
            {
                "NAME": "Server B",
                "ROW": "A",
                "RACK": "A01",
                "RACK_UNIT": 2,
                "SIZE": 1,
                "FUNCTION": "Storage",
                "SNMP": "server-b",
                "SNMP_COMMUNITY": "SampleColo",
            },
            {
                "NAME": "Server C",
                "ROW": "A",
                "RACK": "A01",
                "RACK_UNIT": 3,
                "SIZE": 1,
                "FUNCTION": "Network",
                "SNMP": "server-c",
                "SNMP_COMMUNITY": "SampleColo",
            },
        ])
        plotter = build_scene(asset_data)
        periodic_callback = MagicMock()
        try:
            with patch.object(
                pn.state,
                "add_periodic_callback",
                return_value=periodic_callback,
            ) as add_periodic_callback, patch(
                "modules.snmpdisplay.snmpdisplay.threading.Thread"
            ) as thread, patch.object(
                datadisplay,
                "build_snmp_layout",
                wraps=datadisplay.build_snmp_layout,
            ) as build_snmp_layout:
                layout = datadisplay.build_data_layout(asset_data, plotter)
                device_colors = [
                    plotter.actors[f"_ict_device_{index}"].prop.color.hex_rgba[:7]
                    for index in range(3)
                ]
                legend = layout[0][1]
                selector = layout[1][0]
                selector.value = "snmp"

                self.assertEqual(
                    add_periodic_callback.call_args.kwargs,
                    {
                        "period": config.SNMP_REFRESH_SECONDS * 1000,
                        "start": False,
                    },
                )
                thread.return_value.start.assert_called_once()
                build_snmp_layout.call_args.kwargs["on_results"]([
                    {"Status": "timeout", "Temperature": 37.9},
                    {"Status": "OK", "Temperature (°C)": 38},
                    {"Status": "OK", "Temperature": 42},
                ])
                self.assertEqual(
                    [
                        plotter.actors[f"_ict_device_{index}"].prop.color.hex_rgba[:7]
                        for index in range(3)
                    ],
                    ["#008000", "#ffff00", "#ff0000"],
                )
                self.assertIn("Red (&gt;=42 C)", legend.object)
                self.assertIn("Yellow (38-&lt;42 C)", legend.object)
                self.assertIn("Green (0-&lt;38 C)", legend.object)
                self.assertIn("#ff0000", legend.object)
                self.assertIn("#ffff00", legend.object)
                self.assertIn("#008000", legend.object)
                periodic_callback.start.assert_called_once()

                selector.value = "assets"

                self.assertEqual(
                    [
                        plotter.actors[f"_ict_device_{index}"].prop.color.hex_rgba[:7]
                        for index in range(3)
                    ],
                    device_colors,
                )
                self.assertNotIn("Yellow", legend.object)
                periodic_callback.stop.assert_called_once()
        finally:
            plotter.close()

    def test_snmp_poll_uses_asset_snmp_column_as_hostname(self):
        import asyncio
        from unittest.mock import AsyncMock

        from modules.snmpdisplay import poll_snmp_assets

        engine = MagicMock()
        target = object()
        description = MagicMock()
        description.prettyPrint.return_value = "Test device"
        uptime = MagicMock()
        uptime.prettyPrint.return_value = "12345"
        uptime.__int__.return_value = 12345
        system_name = MagicMock()
        system_name.prettyPrint.return_value = "test-device"
        temperature = MagicMock()
        temperature.prettyPrint.return_value = "35"
        response = [
            ("sysDescr.0", description),
            ("sysUpTime.0", uptime),
            ("sysName.0", system_name),
            ("serial.0", MagicMock(prettyPrint=MagicMock(return_value="FNS1234"))),
            ("temperature.0", temperature),
        ]
        power_oid = MagicMock()
        power_oid.asTuple.return_value = (
            1, 3, 6, 1, 4, 1, 674, 10892, 5, 4, 600, 20, 1, 6, 1
        )
        with patch(
            "modules.snmpdisplay.snmpdisplay.SnmpEngine",
            return_value=engine,
        ), patch(
            "modules.snmpdisplay.snmpdisplay.UdpTransportTarget.create",
            new_callable=AsyncMock,
            return_value=target,
        ) as create_target, patch(
            "modules.snmpdisplay.snmpdisplay.get_cmd",
            new_callable=AsyncMock,
            return_value=(None, 0, 0, response),
        ) as get_cmd, patch(
            "modules.snmpdisplay.snmpdisplay.next_cmd",
            new_callable=AsyncMock,
            return_value=(
                None,
                0,
                0,
                [(power_oid, MagicMock(prettyPrint=MagicMock(return_value="225")))],
            ),
        ):
            rows = asyncio.run(
                poll_snmp_assets(pd.DataFrame([{
                    "NAME": "display label",
                    "SNMP": "Server-01.example.test",
                    "SNMP_COMMUNITY": "SampleColo-01",
                }]))
            )

        create_target.assert_awaited_once_with(
            ("127.0.0.1", 1161),
            timeout=2,
            retries=0,
        )
        self.assertEqual(
            get_cmd.await_args.args[1].communityName,
            "SampleColo-01/server-01.example.test",
        )
        self.assertEqual(rows[0]["Host"], "Server-01.example.test")
        self.assertEqual(rows[0]["System name"], "test-device")
        self.assertEqual(rows[0]["Description"], "Test device")
        self.assertEqual(rows[0]["Serial"], "FNS1234")
        self.assertEqual(rows[0]["Temperature"], 35)
        self.assertEqual(rows[0]["Temperature (°C)"], 35)
        self.assertEqual(rows[0]["Power"], 225)
        self.assertEqual(rows[0]["Uptime (seconds)"], 123.45)
        self.assertEqual(rows[0]["Status"], "OK")
        self.assertEqual(len(get_cmd.await_args.args[4:]), 5)
        from modules.snmpdisplay.snmpdisplay import (
            _serial_oid_for_device,
            _temperature_oid_for_device,
            _power_oid_for_device,
            _parse_temperature_celsius,
            _parse_power,
        )

        self.assertEqual(
            _serial_oid_for_device("server-01.example.test"),
            "1.3.6.1.4.1.674.10892.5.4.300.10.1.8.1",
        )
        self.assertEqual(
            _temperature_oid_for_device("server-01.example.test"),
            "1.3.6.1.4.1.674.10892.5.4.700.20.1.6.1",
        )
        self.assertEqual(
            _power_oid_for_device("server-01.example.test"),
            "1.3.6.1.4.1.674.10892.5.4.600.20.1.6.1",
        )
        self.assertEqual(
            _temperature_oid_for_device("TORA01A"),
            "1.3.6.1.4.1.9.9.91.1.1.1.1.4.1",
        )
        self.assertEqual(
            _temperature_oid_for_device("SANControllerA"),
            "1.3.6.1.4.1.674.11000.1.5.1.1.0",
        )
        self.assertEqual(
            _temperature_oid_for_device("CoreSwitch01"),
            "1.3.6.1.4.1.6027.3.1.1.1.5.0",
        )
        self.assertEqual(
            _temperature_oid_for_device("SANSwitchA"),
            "1.3.6.1.4.1.1588.2.1.1.1.5.0",
        )
        self.assertEqual(_parse_temperature_celsius("35"), 35)
        self.assertEqual(_parse_temperature_celsius("45"), 45)
        self.assertEqual(_parse_power("225"), 225)
        engine.close_dispatcher.assert_called_once_with()

    def test_snmp_poll_reads_temperature_for_storage_and_switch_families(self):
        import asyncio
        from unittest.mock import AsyncMock

        from modules.snmpdisplay import poll_snmp_assets

        hosts = (
            "SANControllerA",
            "SANControllerB",
            "CoreSwitch01",
            "CoreSwitch02",
            "SANSwitchA",
            "SANSwitchB",
        )
        responses = []
        for host in hosts:
            responses.append((
                None,
                0,
                0,
                [
                    ("sysDescr.0", MagicMock(prettyPrint=MagicMock(return_value="Test device"))),
                    ("sysUpTime.0", MagicMock(prettyPrint=MagicMock(return_value="12345"))),
                    ("sysName.0", MagicMock(prettyPrint=MagicMock(return_value=host))),
                    ("serial.0", MagicMock(prettyPrint=MagicMock(return_value=f"{host}-serial"))),
                    ("temperature.0", MagicMock(prettyPrint=MagicMock(return_value="35"))),
                ],
            ))

        with patch(
            "modules.snmpdisplay.snmpdisplay.SnmpEngine",
            return_value=MagicMock(),
        ), patch(
            "modules.snmpdisplay.snmpdisplay.UdpTransportTarget.create",
            new_callable=AsyncMock,
            return_value=object(),
        ), patch(
            "modules.snmpdisplay.snmpdisplay.get_cmd",
            new_callable=AsyncMock,
            side_effect=responses,
        ):
            rows = asyncio.run(
                poll_snmp_assets(pd.DataFrame([
                    {"SNMP": host, "SNMP_COMMUNITY": "DemoColo-01"}
                    for host in hosts
                ]))
            )

        self.assertEqual([row["Temperature"] for row in rows], [35] * len(hosts))

    def test_snmp_uptime_ticks_convert_to_seconds(self):
        import asyncio
        from unittest.mock import AsyncMock

        from modules.snmpdisplay import poll_snmp_assets

        engine = MagicMock()
        uptimes = (8640000, 25400000, 31500000)
        responses = []
        for ticks in uptimes:
            uptime = MagicMock(prettyPrint=MagicMock(return_value=str(ticks)))
            uptime.__int__.return_value = ticks
            responses.append((
                None,
                0,
                0,
                [
                    ("sysDescr.0", MagicMock(prettyPrint=MagicMock(return_value="Test device"))),
                    ("sysUpTime.0", uptime),
                    ("sysName.0", MagicMock(prettyPrint=MagicMock(return_value="test-device"))),
                    ("serial.0", MagicMock(prettyPrint=MagicMock(return_value="TEST123"))),
                    ("temperature.0", MagicMock(prettyPrint=MagicMock(return_value="35"))),
                ],
            ))
        power_oid = MagicMock()
        power_oid.asTuple.return_value = (
            1, 3, 6, 1, 4, 1, 674, 10892, 5, 4, 600, 20, 1, 6, 1
        )
        with patch(
            "modules.snmpdisplay.snmpdisplay.SnmpEngine",
            return_value=engine,
        ), patch(
            "modules.snmpdisplay.snmpdisplay.UdpTransportTarget.create",
            new_callable=AsyncMock,
            return_value=object(),
        ), patch(
            "modules.snmpdisplay.snmpdisplay.get_cmd",
            new_callable=AsyncMock,
            side_effect=responses,
        ), patch(
            "modules.snmpdisplay.snmpdisplay.next_cmd",
            new_callable=AsyncMock,
            return_value=(
                None,
                0,
                0,
                [(power_oid, MagicMock(prettyPrint=MagicMock(return_value="225")))],
            ),
        ):
            rows = asyncio.run(
                poll_snmp_assets(pd.DataFrame([
                    {"SNMP": f"Server-{index}", "SNMP_COMMUNITY": "SampleColo-01"}
                    for index in range(len(uptimes))
                ]))
            )

        self.assertEqual(
            [row["Uptime (seconds)"] for row in rows],
            [86400, 254000, 315000],
        )
        self.assertEqual([row["Temperature"] for row in rows], [35, 35, 35])
        self.assertEqual([row["Power"] for row in rows], [225, 225, 225])
        engine.close_dispatcher.assert_called_once_with()

    def test_snmp_missing_temperature_is_not_replaced_with_uptime(self):
        import asyncio
        from unittest.mock import AsyncMock

        from modules.snmpdisplay import poll_snmp_assets

        engine = MagicMock()
        target = object()
        description = MagicMock(prettyPrint=MagicMock(return_value="Test device"))
        uptime = MagicMock(prettyPrint=MagicMock(return_value="12345"))
        uptime.__int__.return_value = 12345
        system_name = MagicMock(prettyPrint=MagicMock(return_value="test-device"))
        response = [
            ("sysDescr.0", description),
            ("sysUpTime.0", uptime),
            ("sysName.0", system_name),
            ("serial.0", MagicMock(prettyPrint=MagicMock(return_value="FNS1234"))),
            (
                "temperature.0",
                MagicMock(
                    prettyPrint=MagicMock(
                        return_value="No Such Instance currently exists at this OID"
                    )
                ),
            ),
        ]
        power_oid = MagicMock()
        power_oid.asTuple.return_value = (
            1, 3, 6, 1, 4, 1, 674, 10892, 5, 4, 600, 20, 1, 6, 1
        )
        with patch(
            "modules.snmpdisplay.snmpdisplay.SnmpEngine",
            return_value=engine,
        ), patch(
            "modules.snmpdisplay.snmpdisplay.UdpTransportTarget.create",
            new_callable=AsyncMock,
            return_value=target,
        ), patch(
            "modules.snmpdisplay.snmpdisplay.get_cmd",
            new_callable=AsyncMock,
            return_value=(None, 0, 0, response),
        ), patch(
            "modules.snmpdisplay.snmpdisplay.next_cmd",
            new_callable=AsyncMock,
            return_value=(
                None,
                0,
                0,
                [(power_oid, MagicMock(prettyPrint=MagicMock(return_value="225")))],
            ),
        ):
            rows = asyncio.run(
                poll_snmp_assets(pd.DataFrame([{
                    "SNMP": "Server-01",
                    "SNMP_COMMUNITY": "SampleColo-01",
                }]))
            )

        self.assertIsNone(rows[0]["Temperature"])
        self.assertEqual(rows[0]["Uptime (seconds)"], 123.45)
        engine.close_dispatcher.assert_called_once_with()

    def test_display_data_serves_combined_layout_in_browser(self):
        from modules.datadisplay import datadisplay

        plotter = MagicMock()
        layout = MagicMock()
        server = MagicMock()
        with patch("modules.datadisplay.datadisplay.build_data_layout", return_value=layout), patch(
            "modules.datadisplay.datadisplay.pn.serve", return_value=server
        ) as mock_serve:
            result = datadisplay.display_data(pd.DataFrame(), plotter)

        self.assertIs(result, server)
        mock_serve.assert_called_once_with(
            layout,
            port=0,
            show=True,
            threaded=True,
            title="ICT Digital Twin",
            extra_patterns=[
                (
                    r"/ict-digital-twin/(.*)",
                    datadisplay.StaticFileHandler,
                    {"path": str(datadisplay._VTK_INTERACTION_SCRIPT.parent)},
                )
            ],
        )


if __name__ == "__main__":
    unittest.main()
