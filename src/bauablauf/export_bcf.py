"""BCF-Export (.bcf, ZIP stored) — 1:1-Port aus dem HTML-Tool V2.0.1
(_doBCF Z. 3654-3800, calculateBcfCamera Z. 3821-3865).

Ohne WebGL-Renderer wird als Snapshot der 1x1-Placeholder-PNG verwendet
(wie im HTML-Tool, wenn kein Viewer vorhanden ist).
"""
from __future__ import annotations

import base64
import math
import zipfile
from datetime import datetime, timezone

from .util import uuid4, esc_xml, bcf_num, log
from .phases import bcf_title_for_group, bcf_description_for_group
from .categorize import (THEME, effective_statuses, status_cat_key, status_bcf_color,
                         categorize_for_phase_group)

# 1x1-PNG-Platzhalter (JS PLACEHOLDER_PNG)
PLACEHOLDER_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADklEQVQI12P4z8BQDwAEgAF/QualIQAAAABJRU5ErkJggg==")

BCF_VERSION_XML = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<Version VersionId="2.1" xsi:noNamespaceSchemaLocation="version.xsd" '
    'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">\n'
    '\t<DetailedVersion>2.1 B+S AG</DetailedVersion>\n'
    '</Version>\n')


def _bcf_date_str() -> str:
    """JS: toISOString().replace(/\\.\\d+Z$/,'+00:00') -> UTC mit +00:00."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")


def bcf_camera(viewpoint, top_view: bool, bbox):
    """Kamera fuer die Viewpoints.

    Mit gespeichertem Viewpoint (aus den Projekteinstellungen, Three.js-Y-up):
    Achstausch nach IFC/BCF (Z-up): pos=[x+offX, -(z+offZ), y+offY].
    Sonst Draufsicht aus der BBox (Placement-basiert) bzw. Fallback [50,50,200].
    """
    if viewpoint and not top_view and isinstance(viewpoint.get("pos"), list) and isinstance(viewpoint.get("target"), list):
        pos, target = viewpoint["pos"], viewpoint["target"]
        up = viewpoint.get("up") or [0, 1, 0]
        off = viewpoint.get("offset") or [0, 0, 0]
        px, py, pz = pos[0] + off[0], pos[1] + off[1], pos[2] + off[2]
        fx, fy, fz = target[0] - pos[0], target[1] - pos[1], target[2] - pos[2]
        n = math.sqrt(fx * fx + fy * fy + fz * fz) or 1.0
        dir_ifc = [fx / n, -fz / n, fy / n]
        pos_ifc = [px, -pz, py]
        up_ifc = [up[0], -up[2], up[1]]
        fov = int(viewpoint.get("fov") or 60)
        return pos_ifc, dir_ifc, up_ifc, fov, "1.333"
    # Draufsicht
    if bbox:
        mn, mx = bbox["min"], bbox["max"]
        cx = (mn[0] + mx[0]) / 2
        cy = (mn[1] + mx[1]) / 2
        dx = mx[0] - mn[0]
        dy = mx[1] - mn[1]
        max_extent = max(dx, dy, 1.0)
        height = max_extent * 1.5 + mx[2] + 10
        return [cx, cy, height], [0, 0, -1], [0, 1, 0], 60, "1.333"
    return [50, 50, 200], [0, 0, -1], [0, 1, 0], 60, "1.333"


def _markup_bcf(t_guid, title, index, date_str, author, description, c_guid, vp_guid) -> str:
    s = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Markup xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:noNamespaceSchemaLocation="markup.xsd">\n'
        f'\t<Topic Guid="{t_guid}" TopicType="Issue" TopicStatus="Active">\n'
        f'\t\t<Title>{esc_xml(title)}</Title>\n'
        '\t\t<Priority>Normal</Priority>\n'
        f'\t\t<Index>{index}</Index>\n'
        f'\t\t<CreationDate>{date_str}</CreationDate>\n'
        f'\t\t<CreationAuthor>{esc_xml(author)}</CreationAuthor>\n'
        f'\t\t<ModifiedDate>{date_str}</ModifiedDate>\n'
        f'\t\t<ModifiedAuthor>{esc_xml(author)}</ModifiedAuthor>\n'
        f'\t\t<AssignedTo>{esc_xml(author)}</AssignedTo>\n')
    if description:
        s += f'\t\t<Description>{esc_xml(description)}</Description>\n'
    s += (
        '\t</Topic>\n'
        f'\t<Comment Guid="{c_guid}">\n'
        f'\t\t<Date>{date_str}</Date>\n'
        f'\t\t<Author>{esc_xml(author)}</Author>\n'
        f'\t\t<Comment>Viewpoint fuer {esc_xml(title)}</Comment>\n'
        f'\t\t<Viewpoint Guid="{vp_guid}" />\n'
        f'\t\t<ModifiedDate>{date_str}</ModifiedDate>\n'
        f'\t\t<ModifiedAuthor>{esc_xml(author)}</ModifiedAuthor>\n'
        '\t</Comment>\n'
        f'\t<Viewpoints Guid="{vp_guid}">\n'
        '\t\t<Viewpoint>viewpoint.bcfv</Viewpoint>\n'
        '\t\t<Snapshot>snapshot.png</Snapshot>\n'
        '\t</Viewpoints>\n'
        '</Markup>\n')
    return s


def _viewpoint_bcfv(vp_guid, vis, color_groups, cam) -> str:
    pos, direction, up, fov, aspect = cam
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<VisualizationInfo xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
        f'xsi:noNamespaceSchemaLocation="visinfo.xsd" Guid="{vp_guid}">',
        '\t<Components>',
        '\t\t<ViewSetupHints SpacesVisible="false" SpaceBoundariesVisible="false" OpeningsVisible="false" />',
        '\t\t<Visibility DefaultVisibility="false">',
        '\t\t\t<Exceptions>',
    ]
    for g in vis:
        lines.append(f'\t\t\t\t<Component IfcGuid="{esc_xml(g)}" />')
    lines.append('\t\t\t</Exceptions>')
    lines.append('\t\t</Visibility>')
    if color_groups:
        lines.append('\t\t<Coloring>')
        for argb, gids in color_groups:
            lines.append(f'\t\t\t<Color Color="{argb}">')
            for g in gids:
                lines.append(f'\t\t\t\t<Component IfcGuid="{esc_xml(g)}" />')
            lines.append('\t\t\t</Color>')
        lines.append('\t\t</Coloring>')
    lines.append('\t</Components>')
    lines.append('\t<PerspectiveCamera>')
    lines.append('\t\t<CameraViewPoint>')
    lines.append(f'\t\t\t<X>{bcf_num(pos[0])}</X><Y>{bcf_num(pos[1])}</Y><Z>{bcf_num(pos[2])}</Z>')
    lines.append('\t\t</CameraViewPoint>')
    lines.append('\t\t<CameraDirection>')
    lines.append(f'\t\t\t<X>{bcf_num(direction[0])}</X><Y>{bcf_num(direction[1])}</Y><Z>{bcf_num(direction[2])}</Z>')
    lines.append('\t\t</CameraDirection>')
    lines.append('\t\t<CameraUpVector>')
    lines.append(f'\t\t\t<X>{bcf_num(up[0])}</X><Y>{bcf_num(up[1])}</Y><Z>{bcf_num(up[2])}</Z>')
    lines.append('\t\t</CameraUpVector>')
    lines.append(f'\t\t<FieldOfView>{fov}</FieldOfView>')
    lines.append(f'\t\t<AspectRatio>{aspect}</AspectRatio>')
    lines.append('\t</PerspectiveCamera>')
    lines.append('</VisualizationInfo>')
    return "\n".join(lines) + "\n"


def export_bcf(path: str, groups: list, elements: list, annotations: dict,
               author: str, viewpoint=None, top_view: bool = False,
               bbox=None, skip_uncl: bool = False, status_src=None) -> None:
    """Schreibt <pfx>.bcf (ZIP, stored): bcf.version, project.bcfp, je Gruppe ein Topic-Ordner."""
    date_str = _bcf_date_str()
    cam = bcf_camera(viewpoint, top_view, bbox)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_STORED) as z:
        z.writestr("bcf.version", BCF_VERSION_XML)
        z.writestr("project.bcfp",
                   '<?xml version="1.0" encoding="UTF-8"?>\n<ProjectExtension>\n'
                   f'\t<Project ProjectId="{uuid4()}" />\n</ProjectExtension>\n')
        for i, group in enumerate(groups):
            title = bcf_title_for_group(group)
            description = bcf_description_for_group(group, annotations)
            cat = categorize_for_phase_group(elements, group, skip_uncl=skip_uncl)
            t_guid, vp_guid, c_guid = uuid4(), uuid4(), uuid4()
            # sichtbare Komponenten (Reihenfolge wie im JS)
            vis = []
            for key in ("bestand", "already_built", "current_build", "current_demolish", "unclassified"):
                vis.extend(e["global_id"] for e in cat.get(key, []))
            for s in effective_statuses():
                vis.extend(e["global_id"] for e in cat.get(status_cat_key(s["value"]), []))
            # Farbgruppen (nur nicht-leere)
            cg = []
            for key in ("current_demolish", "already_built", "bestand", "current_build", "unclassified"):
                gids = [e["global_id"] for e in cat.get(key, [])]
                if gids:
                    cg.append((THEME[key]["bcf"], gids))
            for s in effective_statuses():
                gids = [e["global_id"] for e in cat.get(status_cat_key(s["value"]), [])]
                if gids:
                    cg.append((status_bcf_color(s), gids))
            z.writestr(f"{t_guid}/markup.bcf", _markup_bcf(t_guid, title, i + 1, date_str, author, description, c_guid, vp_guid))
            z.writestr(f"{t_guid}/viewpoint.bcfv", _viewpoint_bcfv(vp_guid, vis, cg, cam))
            z.writestr(f"{t_guid}/snapshot.png", PLACEHOLDER_PNG)
    log(f"BCF-Export: {path} ({len(groups)} Topics)", "ok")
