### Work with images

Suppose you need to work with images in your codebase, and you want Claude's help analyzing image content.

**1. Add an image to the conversation**

You can use any of these methods:

1. Drag and drop an image into the Claude Code window
2. Copy an image and paste it into the CLI with `Ctrl+V`, or with [`Alt+V` on Windows and WSL](https://code.claude.com/docs/en/interactive-mode#general-controls)
3. Provide an image path to Claude, for example "Analyze this image: /path/to/your/image.png"

**2. Ask Claude to analyze the image**

```text wrap theme={null}
What does this image show?
```

```text wrap theme={null}
Describe the UI elements in this screenshot
```

```text wrap theme={null}
Are there any problematic elements in this diagram?
```

**3. Use images for context**

```text wrap theme={null}
Here's a screenshot of the error. What's causing it?
```

```text wrap theme={null}
This is our current database schema. How should we modify it for the new feature?
```

**4. Get code suggestions from visual content**

```text wrap theme={null}
Generate CSS to match this design mockup
```

```text wrap theme={null}
What HTML structure would recreate this component?
```

> [!TIP]
>
> Tips:
>
> * Use images when text descriptions would be unclear or cumbersome
> * Include screenshots of errors, UI designs, or diagrams for better context
> * You can work with multiple images in a conversation
> * Image analysis works with diagrams, screenshots, mockups, and more
> * When Claude references images (for example, `[Image #1]`), `Cmd+Click` (Mac) or `Ctrl+Click` (Windows/Linux) the link to open the image in your default viewer
