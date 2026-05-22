# PDF Page Editor

A desktop GUI for rearranging, deleting, and merging PDF pages. Built with PyQt6 and PyMuPDF.

## Features

- Open any PDF and browse pages as a thumbnail grid
- **Drag-and-drop** to reorder pages (with a live insert-position indicator)
- **Delete** selected pages
- **Insert** pages from a second PDF at any position
- **Preview** any page at full resolution in a side pane
- **Zoom** thumbnails in and out (5 levels)
- Save the edited page set as a single PDF or as individual per-page PDF files

## Requirements

- Python 3.13+
- [uv](https://github.com/astral-sh/uv)

## Setup

```bash
uv sync
```

## Usage

```bash
uv run main.py
```

### Toolbar actions

| Button | Shortcut | Description |
|---|---|---|
| Open PDF | Ctrl+O | Open a PDF file |
| Insert PDF | Ctrl+I | Insert pages from another PDF after the current selection |
| − / + | Ctrl+− / Ctrl+= | Zoom thumbnails out / in |
| Save PDF | Ctrl+S | Save current page order as a new PDF |
| Save as Separate Files | — | Save each page as its own numbered PDF in a chosen folder |

### Keyboard shortcuts

| Key | Action |
|---|---|
| Delete | Remove selected page(s) |
| Ctrl+Left | Move selected page(s) one position to the left |
| Ctrl+Right | Move selected page(s) one position to the right |

### Typical workflow

1. **Open PDF** — click *Open PDF* or press Ctrl+O.
2. **Reorder** — drag thumbnails to new positions, or use Ctrl+Left / Ctrl+Right to nudge.
3. **Delete** — select one or more pages and press Delete.
4. **Merge** — click *Insert PDF* to pull pages from a second file in at any point.
5. **Save** — click *Save PDF* to write the result, or *Save as Separate Files* to split every page into its own file.
