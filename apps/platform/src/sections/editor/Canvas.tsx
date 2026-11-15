import {
  forwardRef,
  useEffect,
  useImperativeHandle,
  useRef,
  useState,
} from "react";
import Konva from "konva";
import { ImagePlus } from "lucide-react";
import { Button } from "../../ui/primitives";
import {
  Stage,
  Layer as KonvaLayer,
  Rect,
  Text,
  Image as Photo,
  Ellipse,
  RegularPolygon,
  Group,
  Transformer,
  Line,
} from "react-konva";
import { e } from "./copy";
import { fitText } from "./text-layout";
import {
  colors,
  sizes,
  snap,
  type Document,
  type Format,
  type Layer,
} from "./model";

export type CanvasHandle = {
  image: (
    format: Format,
    encoding: "png" | "jpeg",
    quality: number,
  ) => Promise<string>;
};
function ImageNode({
  assetId,
  ...props
}: { assetId: string } & Omit<Konva.ImageConfig, "image">) {
  const [image, setImage] = useState<HTMLImageElement>();
  useEffect(() => {
    let disposed = false;
    const next = new Image();
    next.onload = () => {
      if (!disposed) setImage(next);
    };
    next.src = `/api/v3/editor/assets/${encodeURIComponent(assetId)}/image`;
    return () => {
      disposed = true;
    };
  }, [assetId]);
  return <Photo {...props} image={image} />;
}
export default forwardRef<
  CanvasHandle,
  {
    doc: Document;
    selected: string;
    select: (id: string) => void;
    change: (layer: Layer) => void;
    readonly: boolean;
    safe: boolean;
    addPhoto: () => void;
  }
>(function Canvas(
  { doc, selected, select, change, readonly, safe, addPhoto },
  ref,
) {
  const wrapper = useRef<HTMLDivElement>(null),
    stage = useRef<Konva.Stage>(null),
    content = useRef<Konva.Layer>(null),
    transform = useRef<Konva.Transformer>(null);
  const guideX = useRef<Konva.Line>(null),
    guideY = useRef<Konva.Line>(null);
  const [available, setAvailable] = useState(405);
  const [fontsLoaded, setFontsLoaded] = useState(false);
  useEffect(() => {
    let disposed = false;
    // Konva measures and caches line breaks at Text creation. fonts.ready alone
    // does not request a face that has not yet been used in the DOM.
    void Promise.all(
      [400, 600].map((weight) =>
        document.fonts.load(
          `${weight} 32px "Inter Variable"`,
          "Преимущество — уточните по этикетке",
        ),
      ),
    ).then(() => {
      if (!disposed) setFontsLoaded(true);
    });
    return () => {
      disposed = true;
    };
  }, []);
  useEffect(() => {
    if (fontsLoaded) stage.current?.batchDraw();
  }, [fontsLoaded]);
  const [w, h] = sizes[doc.format],
    scale = Math.min(0.45, available / w);
  useEffect(() => {
    const el = wrapper.current;
    if (!el) return;
    const observer = new ResizeObserver((entries) =>
      setAvailable(Math.max(200, entries[0].contentRect.width)),
    );
    observer.observe(el);
    return () => observer.disconnect();
  }, []);
  useEffect(() => {
    const node = stage.current?.findOne((n: Konva.Node) => n.id() === selected);
    const layer = doc.layers.find((l) => l.id === selected);
    transform.current?.nodes(
      node && layer?.visible && !layer.locked && !readonly ? [node] : [],
    );
  }, [selected, doc.layers, readonly]);
  useImperativeHandle(
    ref,
    () => ({
      image: async (format, encoding, quality) => {
        if (!fontsLoaded) throw new Error(e.error);
        await document.fonts.ready;
        const images = doc.layers.filter(
          (l) => l.kind === "photo" && l.visible,
        );
        if (
          images.some(
            (l) =>
              !(
                content.current?.findOne((n: Konva.Node) => n.id() === l.id) as
                  Konva.Image | undefined
              )?.image(),
          )
        )
          throw new Error(e.error);
        const [ew, eh] = sizes[format],
          ratio = Math.min(ew / w, eh / h);
        const container = document.createElement("div");
        const offscreen = new Konva.Stage({ container, width: ew, height: eh });
        try {
          const background = new Konva.Layer();
          background.add(
            new Konva.Rect({ width: ew, height: eh, fill: doc.background }),
          );
          offscreen.add(background);
          const clone = content.current!.clone({
            scaleX: ratio,
            scaleY: ratio,
            x: (ew - w * ratio) / 2,
            y: (eh - h * ratio) / 2,
          });
          offscreen.add(clone);
          offscreen.draw();
          return offscreen.toDataURL({
            mimeType: `image/${encoding}`,
            quality,
            pixelRatio: 1,
          });
        } finally {
          offscreen.destroy();
        }
      },
    }),
    [doc, w, h, fontsLoaded],
  );
  useEffect(() => {
    // Rasterize at source resolution even when the stage is displayed at 45%.
    const ratio = Math.min(
      4,
      Math.max(window.devicePixelRatio || 1, 1 / scale),
    );
    for (const layer of stage.current?.getLayers() ?? [])
      layer.getCanvas().setPixelRatio(ratio);
    stage.current?.batchDraw();
  }, [scale, fontsLoaded]);
  const node = (l: Layer) => {
    const measurement = new Konva.Text({
      fontFamily: "Inter Variable",
      fontSize: l.font_size ?? 32,
    });
    const fitted = fitText(
      l.text || "",
      l.width,
      l.height,
      l.font_size ?? 32,
      (text, size) => {
        measurement.fontSize(size);
        return measurement.measureSize(text).width;
      },
    );
    measurement.destroy();
    const props = {
      id: l.id,
      x: l.x,
      y: l.y,
      width: l.width,
      height: l.height,
      rotation: l.rotation,
      opacity: l.opacity,
      visible: l.visible,
      draggable: !readonly && !l.locked,
      listening: !l.locked,
      onClick: () => select(l.id),
      onTap: () => select(l.id),
      onDragMove: (ev: Konva.KonvaEventObject<DragEvent>) => {
        const next = snap({ ...l, x: ev.target.x(), y: ev.target.y() }, doc);
        ev.target.position({ x: next.x, y: next.y });
        for (const [axis, guide] of [
          ["x", guideX],
          ["y", guideY],
        ] as const) {
          const at = next.guides.find((g) => g.axis === axis);
          guide.current?.visible(!!at);
          if (at)
            guide.current?.points(
              axis === "x"
                ? [at.position, 0, at.position, h]
                : [0, at.position, w, at.position],
            );
        }
      },
      onDragEnd: (ev: Konva.KonvaEventObject<DragEvent>) => {
        guideX.current?.hide();
        guideY.current?.hide();
        change({ ...l, x: ev.target.x(), y: ev.target.y() });
      },
      onTransformEnd: (ev: Konva.KonvaEventObject<Event>) => {
        const n = ev.target;
        const next = {
          ...l,
          x: n.x(),
          y: n.y(),
          rotation: n.rotation(),
          width: Math.max(8, l.width * n.scaleX()),
          height: Math.max(8, l.height * n.scaleY()),
          ...(l.kind === "text"
            ? {
                font_size:
                  (l.font_size ?? 32) * Math.min(n.scaleX(), n.scaleY()),
              }
            : {}),
        };
        n.scale({ x: 1, y: 1 });
        change(next);
      },
    };
    if (l.kind === "photo")
      return <ImageNode key={l.id} assetId={l.asset_id!} {...props} />;
    if (l.kind === "text")
      return (
        <Text
          key={l.id}
          {...props}
          text={fitted.text}
          fontSize={fitted.size}
          fontFamily="Inter Variable"
          fontStyle="normal"
          letterSpacing={0}
          wrap="none"
          perfectDrawEnabled={false}
          fill={l.fill}
          lineHeight={1.18}
        />
      );
    if (l.kind === "badge")
      return (
        <Group key={l.id} {...props}>
          <Rect
            width={l.width}
            height={l.height}
            fill={l.fill}
            cornerRadius={24}
          />
          <Text
            width={l.width}
            height={l.height}
            text={fitted.text}
            fill={colors.paper}
            fontSize={fitted.size}
            fontFamily="Inter Variable"
            letterSpacing={0}
            align="center"
            verticalAlign="middle"
          />
        </Group>
      );
    if (l.kind === "icon")
      return (
        <Text
          key={l.id}
          {...props}
          text={l.text || "✦"}
          fontSize={Math.min(l.width, l.height)}
          fill={l.fill}
          fontFamily="Inter Variable"
        />
      );
    if (l.shape === "ellipse")
      return (
        <Group key={l.id} {...props}>
          <Ellipse
            x={l.width / 2}
            y={l.height / 2}
            radiusX={l.width / 2}
            radiusY={l.height / 2}
            fill={l.fill}
          />
        </Group>
      );
    if (l.shape === "triangle")
      return (
        <Group key={l.id} {...props}>
          <RegularPolygon
            x={l.width / 2}
            y={l.height / 2}
            sides={3}
            radius={Math.min(l.width, l.height) / 2}
            fill={l.fill}
          />
        </Group>
      );
    return <Rect key={l.id} {...props} fill={l.fill} cornerRadius={16} />;
  };
  return (
    <div
      ref={wrapper}
      className="editor-canvas p10b-canvas"
      role="group"
      aria-label={e.canvas}
      aria-describedby="p10b-keyboard"
      data-fonts-ready={fontsLoaded}
    >
      {fontsLoaded && (
        <Stage
          ref={stage}
          width={w * scale}
          height={h * scale}
          scaleX={scale}
          scaleY={scale}
          onMouseDown={(ev) => {
            if (ev.target === ev.target.getStage()) select("");
          }}
        >
          <KonvaLayer ref={content}>
            <Rect
              width={w}
              height={h}
              fill={doc.background}
              listening={false}
            />
            {doc.layers.map(node)}
          </KonvaLayer>
          <KonvaLayer listening={false}>
            {safe && (
              <Rect
                x={w * 0.05}
                y={h * 0.05}
                width={w * 0.9}
                height={h * 0.9}
                stroke={colors.green}
                dash={[12, 10]}
                strokeWidth={2}
              />
            )}
            <Line
              ref={guideX}
              visible={false}
              stroke={colors.green}
              strokeWidth={2}
            />
            <Line
              ref={guideY}
              visible={false}
              stroke={colors.green}
              strokeWidth={2}
            />
          </KonvaLayer>
          <KonvaLayer>
            <Transformer
              ref={transform}
              rotateEnabled={!readonly}
              flipEnabled={false}
              boundBoxFunc={(old, next) =>
                next.width < 8 || next.height < 8 ? old : next
              }
            />
          </KonvaLayer>
        </Stage>
      )}
      {!doc.layers.some((l) => l.kind === "photo" && l.visible) && (
        <div className="p10b-photo-empty">
          <ImagePlus size={32} />
          <span>{e.noPhoto}</span>
          {!readonly && <Button onClick={addPhoto}>{e.addPhoto}</Button>}
        </div>
      )}
    </div>
  );
});
