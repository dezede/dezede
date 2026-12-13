"use client";

import Divider, { DividerProps } from "@mui/material/Divider";
import Stack, { StackProps } from "@mui/material/Stack";

type Props = Omit<StackProps, "divider"> & {
  // Plain data only, so a server component can pass it.
  dividerProps?: Pick<DividerProps, "orientation" | "flexItem" | "variant">;
};

// Stack clones its `divider` element. When a server component creates that
// element, Next can hand it over as a lazy placeholder and the clone has no
// type ("Element type is invalid"). Creating it here keeps it on the client.
// Drop this wrapper once MUI and Next no longer need it.
export default function DividedStack({ dividerProps, ...rest }: Props) {
  return <Stack {...rest} divider={<Divider {...dividerProps} />} />;
}
