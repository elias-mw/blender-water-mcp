# Adding animations

Finished animations go into this folder and are shown in the gallery of the main README.

| Animation | Video | Small version |
|---|---|---|
| Calm lake | `calm_lake.mp4` | `calm_lake.gif` |
| Boat with wake | `object_wake.mp4` | `object_wake.gif` |
| Breezy lake | `breezy_lake.mp4` | `breezy_lake.gif` |
| Water poured into a pool | `pour_pool.mp4` | `pour_pool.gif` |

GitHub does not play an `.mp4` from the repository inside a README. The simple way is a small GIF that links to the video.

## 1. Make a web version and a GIF

Run this in the folder with your finished video. Change `calm_lake` for the other three.

```bash
ffmpeg -i calm_lake_original.mp4 -vf "scale=1280:-2" -c:v libx264 -crf 23 -preset slow -pix_fmt yuv420p -movflags +faststart -an calm_lake.mp4
ffmpeg -t 5 -i calm_lake.mp4 -vf "fps=12,scale=640:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=128[p];[b][p]paletteuse=dither=bayer:bayer_scale=4" -loop 0 calm_lake.gif
```

If your render is a folder of pictures (`0001.png`, `0002.png`, ...), make the video first:

```bash
ffmpeg -framerate 24 -i %04d.png -c:v libx264 -crf 16 -pix_fmt yuv420p calm_lake_original.mp4
```

Keep each GIF below 10 MB so that the page loads quickly. If it is larger, lower `-t 5`, `fps=12` or `scale=640`.

## 2. Add the files

Copy both files into `docs/media/`.

## 3. Add them to the README

In the main `README.md`, find the comment that starts with `ANIMATIONS`. Paste this line below it, one line per animation:

```markdown
[![Calm lake, animated](docs/media/calm_lake.gif)](docs/media/calm_lake.mp4)
```

## 4. Publish

```bash
git add docs/media README.md
git commit -m "Add calm lake animation"
git push
```

## A video player instead of a GIF

1. On GitHub, open **Issues > New issue** and choose any form with a large text field.
2. Drag the `.mp4` into the text field and wait until a link that starts with `https://github.com/user-attachments/assets/` appears.
3. Copy the link. You do not need to submit the issue.
4. Paste the link into the README on a line of its own, with an empty line above and below.

## Size limits

Checked in GitHub's documentation on 28 December 2026.

| Where | Limit |
|---|---|
| Video dragged into a text field, free plan | 10 MB |
| Video dragged into a text field, paid plan | 100 MB |
| GIF or picture dragged into a text field | 10 MB |
| File added to a repository in the browser | 25 MiB |
| File pushed with git | Warning above 50 MiB, refused above 100 MiB |

Sources: [Attaching files](https://docs.github.com/en/get-started/writing-on-github/working-with-advanced-formatting/attaching-files), [About large files on GitHub](https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github).

A larger original can be attached to a [release](https://github.com/elias-mw/blender-water-mcp/releases) instead.
