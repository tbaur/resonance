/**
 * Copyright (c) 2026 tbaur
 *
 * Licensed under the Apache License, Version 2.0
 * See LICENSE file for full license text
 *
 * State that survives a reload of the page that shows it.
 */

import { type Dispatch, type SetStateAction, useEffect, useState } from 'react';
import { handedOver, handOver } from '@/lib/reloadHandoff';

/** `useState`, starting from the value this page had before a reload, or null. */
export function useHandedOverState<T>(
  name: string,
  isShape: (value: unknown) => value is T,
): [T | null, Dispatch<SetStateAction<T | null>>] {
  const [value, setValue] = useState<T | null>(() => handedOver(name, isShape));
  useEffect(() => handOver(name, () => value ?? undefined), [name, value]);
  return [value, setValue];
}
