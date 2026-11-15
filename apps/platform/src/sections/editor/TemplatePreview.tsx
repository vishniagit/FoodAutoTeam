import { colors, template, type Asset, type Document } from "./model";

import { fitText } from "./text-layout";

export default function TemplatePreview({
  name,
  title,
  photo,
}: {
  name: NonNullable<Document["template"]>;
  title: string;
  photo?: Asset;
}) {
  const doc = template(name, title);
  return (
    <svg className="p10b-template-preview" viewBox="0 0 900 1200" aria-hidden>
      <rect width={900} height={1200} fill={doc.background} />
      {doc.layers.map((layer, index) => {
        const fitted = fitText(
          layer.text || "",
          layer.width,
          layer.height,
          layer.font_size ?? 32,
          (text, size) => text.length * size * 0.6,
        );
        return layer.kind === "shape" ? (
          <rect
            key={index}
            x={layer.x}
            y={layer.y}
            width={layer.width}
            height={layer.height}
            rx={24}
            fill={layer.fill}
          />
        ) : layer.kind === "badge" ? (
          <g key={index}>
            <rect
              x={layer.x}
              y={layer.y}
              width={layer.width}
              height={layer.height}
              rx={24}
              fill={layer.fill}
            />
            <text
              x={layer.x + layer.width / 2}
              y={layer.y + layer.height / 2}
              dominantBaseline="central"
              textAnchor="middle"
              fontSize={fitted.size}
              fill={colors.paper}
            >
              {layer.text}
            </text>
          </g>
        ) : (
          <text key={index} fill={layer.fill} fontSize={fitted.size}>
            {fitted.text.split("\n").map((line, row) => (
              <tspan
                key={row}
                x={layer.x}
                y={layer.y + (row + 1) * fitted.size * 1.18}
              >
                {line}
              </tspan>
            ))}
          </text>
        );
      })}
      {photo && (
        <image
          href={photo.image_url}
          x={150}
          y={360}
          width={600}
          height={630}
          preserveAspectRatio="xMidYMid meet"
        />
      )}
    </svg>
  );
}
