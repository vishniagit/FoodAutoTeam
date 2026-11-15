import { Checkbox } from "../../ui/primitives";
export function Choice(props: {
  label: string;
  checked: boolean;
  onChange: (value: boolean) => void;
}) {
  return (
    <label className="p13b-choice">
      <Checkbox {...props} />
      <span>{props.label}</span>
    </label>
  );
}
