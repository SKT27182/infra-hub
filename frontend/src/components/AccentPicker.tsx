import { Check } from 'lucide-react'
import { cn } from '@/lib/utils'
import { ACCENT_PRESETS } from '@/lib/accent-presets'
import { useAccentColor } from '@/hooks/useAccentColor'
import { useTheme } from '@/components/theme-provider'

export function AccentPicker() {
  const { accentId, setAccent } = useAccentColor()
  const { resolvedTheme } = useTheme()

  return (
    <div role="group" aria-label="Accent colour" className="flex flex-wrap gap-2">
      {ACCENT_PRESETS.map((preset) => {
        const selected = accentId === preset.id
        return (
          <button
            key={preset.id}
            type="button"
            aria-pressed={selected}
            onClick={() => setAccent(preset.id)}
            className={cn(
              'flex h-9 items-center gap-2 rounded-md border px-3 text-sm',
              selected ? 'border-primary' : 'border-input hover:bg-accent',
            )}
          >
            <span
              aria-hidden="true"
              className="inline-flex size-4 items-center justify-center rounded-sm"
              style={{ backgroundColor: preset[resolvedTheme].primary }}
            >
              {selected && (
                <Check
                  className="size-3"
                  style={{ color: preset[resolvedTheme].primaryForeground }}
                />
              )}
            </span>
            {preset.label}
          </button>
        )
      })}
    </div>
  )
}
