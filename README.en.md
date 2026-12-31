# morpheion-agentkit

[简体中文](README.md) · **English**　|　`0.0.1` · Blender 4.5

Build 3D models locally from cross sections or parametric functions, then check the evaluated meshes and assemblies in Blender. The command line, Blender sidebar, Codex plugin and DSH Web preset share the same modeling tools.

![Three included examples, left to right: a teal knob, a cuff with two sliding rings and a violet pendant](docs/showcase.png)

## Where are the Blender add-ons?

Both add-on ZIPs are built in **`studio/plugins/`** under the repository root. Git tracks the source files only, so this directory may be missing in a fresh clone. If you already have the standalone toolkit, extract it and look in its `plugins/` folder for both ZIPs.

| Add-on | Source directory | Installer after building from source |
|---|---|---|
| Main modeling tools | [`studio/morpheion_agentkit/`](studio/morpheion_agentkit/) | `studio/plugins/morpheion-agentkit.zip` |
| Figure guide (can be installed independently) | [`studio/figure/figure_guide/`](studio/figure/figure_guide/) | `studio/plugins/figure_guide.zip` |

**Build from source**　Use Python 3.11 or later from the repository root. The first command builds the main add-on and the second builds the figure guide. Run either or both. On Windows, use `python` in place of `python3` if needed.

```bash
python3 -B studio/plugin_build.py
python3 -B studio/figure/build.py
```

**Install in Blender 4.5**　Open **Edit → Preferences → Add-ons** and choose **Install from Disk** from the top-right menu. Select an add-on ZIP from the table above without extracting it. Check that the add-on is enabled, then press `N` in the 3D Viewport and open the **造型台** tab. Install each ZIP separately if you want both.

## Three examples you can run

| Example and source | What to try | Measured in Blender 4.5.16 |
|---|---|---|
| [Knob](studio/samples/knob.json) | Shape the foot, neck and rounded cap with 15 cross sections. | The 34 mm loft evaluated to 5,472 triangles, with no boundary edges or self-intersection pairs. |
| [Cuff with two sliding rings](studio/samples/bracelet.cpp) | Increase the horizontal radius from 22 to 24 mm. The ring anchors follow the cuff. | The cuff widened from 44 to 48 mm. All three part pairs were checked in both versions, with no intersections detected. |
| [Violet pendant](studio/samples/pendant.cpp) | Increase the petal height from 13 to 15 mm and watch the connector move. | The petal control mesh grew from 14.55 to 16.55 mm tall. Neither version showed intersections between parts. |

The image shows default parameters, with display materials, studio lighting and a separate scale for each object. These static checks do not cover collisions during movement.

## Quick start

Use Python 3.11 or later, NumPy and Blender 4.5. Put Blender on your PATH or set `BLENDER` to its executable. The CLI prefers Blender’s bundled Python. Set `MORPHEION_AGENTKIT_PYTHON` to choose another interpreter with NumPy.

Run these commands from the repository root. On Windows, use `studio\cli.cmd`. The [Windows guide](studio/windows.md) is in Chinese.

```bash
./studio/cli --version
./studio/cli help
./studio/cli plan loft
./studio/cli loft studio/samples/knob.json --validate
./studio/cli loft studio/samples/knob.json --sample
./studio/cli stop
```

`--validate` returns measurements. `--sample` saves and reopens a standalone Blender file. Look for its path under `样件` in the JSON response. The CLI currently uses Chinese labels. Run `stop` when finished to shut down the background worker.

<details>
<summary>Compare the cuff and pendant variants on Linux</summary>

Function generation requires g++, bubblewrap, prlimit and libseccomp. Run only trusted C++ sources. The commands below leave the supplied examples unchanged.

```bash
./studio/cli generate studio/samples/bracelet.cpp --error 0.015 --validate
./studio/cli generate studio/samples/bracelet.cpp --params '{"横半径":24}' --error 0.015 --validate
./studio/cli generate studio/samples/pendant.cpp --error 0.015 --validate
./studio/cli generate studio/samples/pendant.cpp --params '{"瓣高":15}' --error 0.015 --validate
./studio/cli stop
```

Under `部件` (parts), compare `控制网格尺寸mm` (control mesh dimensions in mm). Under `组装` (assembly), check `交叉对数` (intersecting pairs). Replace `--validate` with `--sample` to inspect the result in Blender.

</details>

## Character study · Zilian, the Violet Lotus

![Full view of Zilian with long hair, layered sleeves and a trailing skirt](docs/zilian-full.png)

[View the full-resolution portrait (2400 × 2880)](docs/zilian-portrait.png)

The full-length and upper-body views use the same pose. The wings, halo and backdrop are hidden so the hair, sleeves and skirt read clearly against the page. The four upper-body views below use the same orthographic scale. Click any view to inspect it at full resolution.

| Front · 0° | Three-quarter · 36° |
|:---:|:---:|
| [![Front view of the crown and neckline](docs/zilian-front.png)](docs/zilian-front.png) | [![Three-quarter view of the hair and shoulder](docs/zilian-angle.png)](docs/zilian-angle.png) |

| Profile · 90° | Back · 180° |
|:---:|:---:|
| [![Profile showing the face and hair volume](docs/zilian-side.png)](docs/zilian-side.png) | [![Back view of the layered hair](docs/zilian-back.png)](docs/zilian-back.png) |

Use the front view to check the alignment of the crown and neckline. Turn to the three-quarter and profile views to see where the hair overlaps the cheek. The back view shows how the locks separate. Only the renders are included. The character model, rig, textures and training data remain outside this repository.

## Installation and builds

- The [modeling manual](studio/README.md) and [tool roadmap](studio/roadmap.md) describe commands, dependencies and test coverage in Chinese.
- Run `python3 -B studio/release.py` to build the standalone toolkit with both Blender add-ons at `studio/release/morpheion-agentkit-0.0.1.zip`.
- The [local Codex plugin](codex-morpheion-agentkit/README.md) and [DSH Web preset](dsh-morpheion-agentkit/README.md) require Node.js 22+ and npm. Run `python3 -B codex-morpheion-agentkit/build.py` to build both packages.
- The [modeling skill](.agents/skills/morpheion-agentkit-modeling/SKILL.md) guides diagnosis and verification. The tools run with your local user permissions. Use only trusted projects and inputs.

## License

The project's code, documentation and generic examples use [MITNC-1.0](LICENSE), which includes restrictions on use and redistribution by certain parties. The toolkit license excludes Zilian's character design and renders. Third-party components retain their own licenses.
