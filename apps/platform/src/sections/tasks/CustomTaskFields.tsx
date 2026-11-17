import { createContext, useContext } from "react";
import type { CustomField, FieldValues } from "../../ui/customization-api";
import { fieldText } from "../../ui/custom-field-model";
import { CustomFieldValue } from "../../ui/CustomFields";
export const CustomTaskFields = createContext<{
  fields: CustomField[];
  values: FieldValues;
  visible: string[];
} | null>(null);
export function TaskCustomValues({ id }: { id: string }) {
  const context = useContext(CustomTaskFields);
  if (
    !context ||
    !context.fields.some((f) => context.visible.includes(`cf_${f.key}`))
  )
    return null;
  return (
    <div className="q9-task-fields">
      {context.fields
        .filter((f) => context.visible.includes(`cf_${f.key}`))
        .map((field) => (
          <span
            key={field.key}
            title={`${field.label}: ${fieldText(field, context.values[id]?.[field.key])}`}
          >
            {field.label}:{" "}
            <CustomFieldValue
              field={field}
              entry={context.values[id]?.[field.key]}
            />
          </span>
        ))}
    </div>
  );
}
