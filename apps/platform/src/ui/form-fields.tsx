import { cloneElement, useId, useRef, useState, type ReactElement, type HTMLAttributes, type TextareaHTMLAttributes, type InputHTMLAttributes, type ReactNode } from "react";
import * as Check from "@radix-ui/react-checkbox";
import * as Toggle from "@radix-ui/react-switch";
import * as Dropdown from "@radix-ui/react-select";
import { Check as CheckIcon, ChevronDown } from "lucide-react";
import { layoutCopy as l1 } from "../i18n/layout";
import { Button } from "./primitives";

export function Field({
  label,
  hint,
  labelAside,
  error,
  id: suppliedId,
  children,
  className = "",
}: {
  label: string;
  hint?: string;
  labelAside?: ReactNode;
  error?: string;
  id?: string;
  children: ReactElement<HTMLAttributes<HTMLElement>>;
  className?: string;
}) {
  const generated = useId();
  const id = suppliedId ?? generated;
  const describedBy =
    [
      children.props["aria-describedby"],
      hint && `${id}-hint`,
      error && `${id}-error`,
    ]
      .filter(Boolean)
      .join(" ") || undefined;
  const name = <label id={`${id}-label`} htmlFor={id} title={label}>{label}</label>;
  return (
    <div className={`field ${className}`}>
      {labelAside ? <div className="field-label-with-help">{name}{labelAside}</div> : name}
      {cloneElement(children, {
        id,
        "aria-labelledby":
          children.props["aria-labelledby"] ??
          (children.props["aria-label"] ? undefined : `${id}-label`),
        "aria-describedby": describedBy,
        "aria-invalid": error ? true : children.props["aria-invalid"],
      })}
      {hint && <small id={`${id}-hint`}>{hint}</small>}
      {error && (
        <small className="field-error" id={`${id}-error`} role="alert">
          {error}
        </small>
      )}
    </div>
  );
}

export function FormSection({
  title,
  description,
  children,
  className = "",
}: {
  title?: string;
  description?: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <fieldset className={`form-section ${className}`}>
      {title && <legend>{title}</legend>}
      {description && <p className="muted">{description}</p>}
      <div className="form-section-grid">{children}</div>
    </fieldset>
  );
}

export function Input({
  label,
  hint,
  labelAside,
  error,
  placeholder,
  ...props
}: InputHTMLAttributes<HTMLInputElement> & {
  label: string;
  hint?: string;
  labelAside?: ReactNode;
  error?: string;
}) {
  if (props.type === "file")
    return <FileInput label={label} hint={hint} error={error} {...props} />;
  const fallback = !placeholder?.trim() &&
    (!props.type || ["text", "search", "tel", "url", "email", "password", "number"].includes(props.type));
  return (
    <Field label={label} labelAside={labelAside} hint={hint} error={error} id={props.id}>
      <input {...props} placeholder={fallback ? label : placeholder}
        data-fallback-placeholder={fallback || undefined} />
    </Field>
  );
}

export function Textarea({
  label,
  hint,
  error,
  placeholder,
  ...props
}: TextareaHTMLAttributes<HTMLTextAreaElement> & {
  label: string;
  hint?: string;
  error?: string;
}) {
  return (
    <Field label={label} hint={hint} error={error} id={props.id}>
      <textarea rows={4} {...props} placeholder={placeholder?.trim() ? placeholder : label}
        data-fallback-placeholder={!placeholder?.trim() || undefined} />
    </Field>
  );
}

export function FileInput({
  label,
  hint,
  error,
  onChange,
  onFileChange,
  ...props
}: Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "defaultValue"> & {
  label: string;
  hint?: string;
  error?: string;
  onFileChange?: (file: File | null) => void;
}) {
  const generatedId = useId();
  const id = props.id ?? generatedId;
  const input = useRef<HTMLInputElement>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [dragging, setDragging] = useState(false);
  const change = (list: FileList | null) => {
    const next = Array.from(list ?? []);
    setFiles(next);
    onFileChange?.(next[0] ?? null);
  };
  const choose = () => input.current?.click();
  const clear = () => {
    if (!input.current) return;
    input.current.value = "";
    input.current.dispatchEvent(new Event("change", { bubbles: true }));
  };
  return (
    <div className={`field file-field ${dragging ? "file-dragging" : ""}`}>
      <label id={`${id}-label`} htmlFor={id}>
        {label}
      </label>
      <input
        {...props}
        id={id}
        ref={input}
        type="file"
        className="sr-only file-native"
        tabIndex={-1}
        aria-describedby={hint || error ? `${id}-hint` : undefined}
        onChange={(event) => {
          change(event.target.files);
          onChange?.(event);
        }}
      />
      <div
        className="file-drop"
        onDragOver={(event) => {
          if (!props.disabled) {
            event.preventDefault();
            setDragging(true);
          }
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(event) => {
          event.preventDefault();
          event.stopPropagation();
          setDragging(false);
          if (props.disabled || !input.current) return;
          const transfer = new DataTransfer();
          Array.from(event.dataTransfer.files)
            .slice(0, props.multiple ? undefined : 1)
            .forEach((file) => transfer.items.add(file));
          input.current.files = transfer.files;
          input.current.dispatchEvent(new Event("change", { bubbles: true }));
        }}
      >
        <Button type="button" disabled={props.disabled} onClick={choose}>
          {l1.chooseFile}
        </Button>
        <span className="file-summary" role="status">
          {files.length
            ? files
                .map((file) => `${file.name} · ${l1.fileSize(file.size)}`)
                .join(", ")
            : l1.dropFile}
        </span>
        {!!files.length && (
          <Button
            type="button"
            variant="ghost"
            disabled={props.disabled}
            onClick={clear}
          >
            {l1.removeFile}
          </Button>
        )}
      </div>
      {(hint || error) && (
        <small
          id={`${id}-hint`}
          className={error ? "field-error" : undefined}
          role={error ? "alert" : undefined}
        >
          {error || hint}
        </small>
      )}
    </div>
  );
}

export type Option = { value: string; label: string };

export function Select({
  label,
  accessibleLabel,
  value,
  onChange,
  options,
  hint,
  labelAside,
  error,
  required,
  disabled,
}: {
  hint?: string;
  labelAside?: ReactNode;
  error?: string;
  required?: boolean;
  disabled?: boolean;
  label: string;
  accessibleLabel?: string;
  value: string;
  onChange: (value: string) => void;
  options: readonly Option[];
}) {
  return (
    <Dropdown.Root
      value={value}
      onValueChange={onChange}
      required={required}
      disabled={disabled}
    >
      <Field label={label} labelAside={labelAside} hint={hint} error={error} className="select-field">
        <Dropdown.Trigger
          className="select"
          aria-label={accessibleLabel ?? label}
          title={options.find((o) => o.value === value)?.label}
        >
          <Dropdown.Value data-select-value="" />
          <Dropdown.Icon>
            <ChevronDown size={14} />
          </Dropdown.Icon>
        </Dropdown.Trigger>
      </Field>
      <Dropdown.Portal>
        <Dropdown.Content
          className="select-content"
          position="popper"
          sideOffset={5}
        >
          <Dropdown.Viewport>
            {options.map((o) => (
              <Dropdown.Item
                className="select-item"
                key={o.value}
                value={o.value}
              >
                <Dropdown.ItemText>{o.label}</Dropdown.ItemText>
                <Dropdown.ItemIndicator>
                  <CheckIcon size={14} />
                </Dropdown.ItemIndicator>
              </Dropdown.Item>
            ))}
          </Dropdown.Viewport>
        </Dropdown.Content>
      </Dropdown.Portal>
    </Dropdown.Root>
  );
}

export function Checkbox({
  label,
  checked,
  onChange,
  showLabel = false,
  disabled = false,
}: {
  label: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
  showLabel?: boolean;
  disabled?: boolean;
}) {
  const control = (
    <Check.Root
      className="checkbox"
      aria-label={label}
      checked={checked}
      disabled={disabled}
      onCheckedChange={(v) => onChange(v === true)}
    >
      <Check.Indicator>
        <CheckIcon size={14} />
      </Check.Indicator>
    </Check.Root>
  );
  return showLabel ? (
    <label className="checkbox-label">
      {control}
      <span>{label}</span>
    </label>
  ) : (
    control
  );
}

export function Switch({
  label,
  ariaLabel = label,
  checked,
  onChange,
  disabled,
}: {
  label: string;
  ariaLabel?: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
  disabled?: boolean;
}) {
  return (
    <label className="switch-label">
      <Toggle.Root
        className="switch"
        aria-label={ariaLabel}
        checked={checked}
        onCheckedChange={onChange}
        disabled={disabled}
      >
        <Toggle.Thumb className="switch-thumb" />
      </Toggle.Root>
      {label}
    </label>
  );
}
