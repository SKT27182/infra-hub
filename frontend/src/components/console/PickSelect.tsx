import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'

interface PickSelectProps {
  label: string
  value: string
  onChange: (value: string) => void
  options: readonly { value: string; label?: string }[]
  placeholder?: string
  disabled?: boolean
  className?: string
}

/** Select with an accessible name; the shadcn trigger carries the label. */
export function PickSelect({
  label,
  value,
  onChange,
  options,
  placeholder,
  disabled,
  className,
}: PickSelectProps) {
  return (
    <Select value={value || undefined} onValueChange={onChange} disabled={disabled}>
      <SelectTrigger aria-label={label} className={className ?? 'min-w-44'}>
        <SelectValue placeholder={placeholder ?? label} />
      </SelectTrigger>
      <SelectContent>
        {options.map((option) => (
          <SelectItem key={option.value} value={option.value}>
            {option.label ?? option.value}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  )
}
