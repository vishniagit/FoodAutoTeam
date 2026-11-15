import { copy2 } from "../i18n/iteration2";
import { useEffect, useRef, useState } from "react";
import { Stage, Layer, Rect, Text, Image as KonvaImage } from "react-konva";
import type Konva from "konva";
import { data, photoUrl } from "./content";
import { useLab } from "./context";
import { c } from "../i18n/real";
import { Badge, Button, Card, Input, Select } from "../ui/primitives";
import { usePalette } from "../ui/use-palette";
const tokens = [
  "--surface",
  "--text",
  "--accent",
  "--accent-soft",
  "--on-accent",
  "--art",
  "--art-ink",
] as const;
export default function Editor() {
  const { productId } = useLab();
  const p = data.products.find((p) => p.id === productId) ?? data.products[0];
  const [headline, setHeadline] = useState(p.name),
    [subtitle, setSubtitle] = useState<string>(copy2.s007),
    [badge, setBadge] = useState("SLIMTEAM"),
    [template, setTemplate] = useState("natural"),
    [selected, setSelected] = useState("headline"),
    [showPhoto, setShowPhoto] = useState(true),
    [image, setImage] = useState<HTMLImageElement | null>(null);
  const [positions, setPositions] = useState({
    headline: { x: 64, y: 100 },
    subtitle: { x: 64, y: 1050 },
    photo: { x: 150, y: 360 },
    badge: { x: 64, y: 44 },
  });
  const layer = selected as keyof typeof positions,
    position = positions[layer];
  const move = (x: number, y: number) =>
    setPositions((old) => ({
      ...old,
      [layer]: {
        x: Math.max(0, Math.min(820, x)),
        y: Math.max(0, Math.min(1150, y)),
      },
    }));
  const ref = useRef<Konva.Stage>(null);
  const palette = usePalette(tokens);
  const stageScale = 0.45;
  useEffect(() => {
    const src = photoUrl(p.photo);
    if (!src) return;
    let cancelled = false;
    const next = new Image();
    next.onload = () => {
      if (!cancelled) setImage(next);
    };
    next.src = src;
    return () => {
      cancelled = true;
    };
  }, [p.photo]);
  const productImage = image
    ? { width: 600, height: Math.min(630, (600 * image.height) / image.width) }
    : { width: 600, height: 600 };
  function download() {
    if (!ref.current) return;
    const link = document.createElement("a");
    link.download = `slimteam-${p.code}-900x1200.png`;
    link.href = ref.current.toDataURL({ pixelRatio: 1 / stageScale });
    link.click();
  }
  return (
    <div className="editor-v2">
      <Card title={copy2.s008}>
        <div className="stack">
          {[
            ["headline", c.headline],
            ["photo", c.photo],
            ["subtitle", c.subtitle],
            ["badge", c.badge],
          ].map(([id, label]) => (
            <Button
              key={id}
              variant={selected === id ? "primary" : "ghost"}
              onClick={() => setSelected(id)}
            >
              {label}
            </Button>
          ))}
          <Button onClick={() => setShowPhoto((v) => !v)}>
            {showPhoto ? copy2.s009 : copy2.s010}
          </Button>
          <span className="small muted">{copy2.s011}</span>
        </div>
      </Card>
      <div className="editor-workspace">
        <div className="row-between">
          <span className="small muted">{c.infographics}</span>
          <Badge>45%</Badge>
        </div>
        <div
          className="editor-canvas"
          tabIndex={0}
          role="img"
          aria-label={copy2.f1(headline)}
          aria-describedby="canvas-keyboard-help"
          onKeyDown={(e) => {
            const d: Record<string, [number, number]> = {
              ArrowLeft: [-1, 0],
              ArrowRight: [1, 0],
              ArrowUp: [0, -1],
              ArrowDown: [0, 1],
            };
            if (d[e.key]) {
              e.preventDefault();
              const step = e.shiftKey ? 16 : 4;
              move(
                position.x + d[e.key][0] * step,
                position.y + d[e.key][1] * step,
              );
            }
          }}
        >
          <Stage
            ref={ref}
            width={900 * stageScale}
            height={1200 * stageScale}
            scaleX={stageScale}
            scaleY={stageScale}
          >
            <Layer>
              <Rect
                width={900}
                height={1200}
                fill={
                  template === "natural"
                    ? palette["--accent-soft"]
                    : palette["--surface"]
                }
              />
              <Rect
                x={36}
                y={324}
                width={828}
                height={696}
                cornerRadius={24}
                fill={palette["--surface"]}
              />
              <Rect
                x={positions.badge.x - 16}
                y={positions.badge.y - 8}
                width={240}
                height={48}
                cornerRadius={24}
                fill={palette["--accent"]}
              />
              <Text
                x={positions.badge.x}
                y={positions.badge.y}
                text={badge}
                fontSize={28}
                fontFamily="Inter Variable"
                fill={palette["--on-accent"]}
                draggable
                onClick={() => setSelected("badge")}
                onDragEnd={(e) =>
                  setPositions((old) => ({
                    ...old,
                    badge: { x: e.target.x(), y: e.target.y() },
                  }))
                }
              />
              <Text
                x={positions.headline.x}
                y={positions.headline.y}
                width={772}
                text={headline}
                fontFamily="Inter Variable"
                fontSize={50}
                fontStyle="600"
                lineHeight={1.15}
                fill={palette["--text"]}
                draggable
                onClick={() => setSelected("headline")}
                onDragEnd={(e) =>
                  setPositions((old) => ({
                    ...old,
                    headline: { x: e.target.x(), y: e.target.y() },
                  }))
                }
              />
              {image && showPhoto && (
                <KonvaImage
                  image={image}
                  x={positions.photo.x}
                  y={positions.photo.y}
                  width={productImage.width}
                  height={productImage.height}
                  draggable
                  onClick={() => setSelected("photo")}
                  onDragEnd={(e) =>
                    setPositions((old) => ({
                      ...old,
                      photo: { x: e.target.x(), y: e.target.y() },
                    }))
                  }
                />
              )}
              <Text
                x={positions.subtitle.x}
                y={positions.subtitle.y}
                width={772}
                text={subtitle}
                fontFamily="Inter Variable"
                fontSize={32}
                fill={palette["--text"]}
                draggable
                onClick={() => setSelected("subtitle")}
                onDragEnd={(e) =>
                  setPositions((old) => ({
                    ...old,
                    subtitle: { x: e.target.x(), y: e.target.y() },
                  }))
                }
              />
              <Text
                x={64}
                y={1136}
                text={p.code}
                fontFamily="Inter Variable"
                fontSize={24}
                fill={palette["--text"]}
              />
            </Layer>
          </Stage>
        </div>
        <p className="small muted" id="canvas-keyboard-help">
          {c.editorHint}
        </p>
      </div>
      <Card title={copy2.s012}>
        <div className="stack">
          <Input
            label={copy2.s013}
            value={headline}
            onChange={(e) => setHeadline(e.target.value)}
          />
          <Input
            label={copy2.s014}
            value={subtitle}
            onChange={(e) => setSubtitle(e.target.value)}
          />
          <Input
            label={copy2.s015}
            value={badge}
            onChange={(e) => setBadge(e.target.value)}
          />
          <div className="attribute-grid">
            <Input
              label={copy2.s016}
              type="number"
              value={position.x}
              onChange={(e) => move(Number(e.target.value), position.y)}
            />
            <Input
              label={copy2.s017}
              type="number"
              value={position.y}
              onChange={(e) => move(position.x, Number(e.target.value))}
            />
          </div>
          <Select
            label={copy2.s018}
            value={template}
            onChange={setTemplate}
            options={[
              { value: "natural", label: copy2.s019 },
              { value: "clean", label: copy2.s020 },
            ]}
          />
          <Button variant="primary" disabled={!image} onClick={download}>
            {copy2.s021}
          </Button>
          <p className="small muted">{copy2.s022}</p>
        </div>
      </Card>
    </div>
  );
}
