import Box from "@mui/material/Box";

const INDENT_STEP_PX = 30;
const INDENT_LEVELS = 11;
const indentRules = Object.fromEntries(
  Array.from({ length: INDENT_LEVELS }, (_, i) => [
    `p.indent-${i + 1}`,
    { paddingLeft: `${(i + 1) * INDENT_STEP_PX}px` },
  ]),
);

export default function RichText({ value }: { value: string }) {
  return (
    <Box>
      <Box
        dangerouslySetInnerHTML={{ __html: value }}
        sx={{
          textAlign: "justify",
          whiteSpace: "normal",
          ".responsive-object": {
            position: "relative",
            clear: "both",
            "& iframe, & object, & embed": {
              position: "absolute",
              top: 0,
              left: 0,
              width: "100%",
              height: "100%",
            },
          },
          "align-center, align-right": {
            display: "block",
          },
          "align-center": {
            textAlign: "center",
          },
          "align-right": {
            textAlign: "right",
          },
          ...indentRules,
          hr: {
            borderTopWidth: 0,
            borderStyle: "solid",
          },
        }}
      />
      {/* Clearfix */}
      <Box sx={{ clear: "both" }} />
    </Box>
  );
}
