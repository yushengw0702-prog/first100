const placeholderSvg =
  "data:image/svg+xml;utf8," +
  encodeURIComponent(
    '<svg xmlns="http://www.w3.org/2000/svg" width="900" height="900" viewBox="0 0 900 900">' +
      '<rect width="900" height="900" rx="90" fill="#fffdf8"/>' +
      '<circle cx="450" cy="430" r="230" fill="#c9f06b"/>' +
      '<rect x="320" y="290" width="260" height="330" rx="54" fill="#10201c"/>' +
      '<rect x="360" y="330" width="180" height="92" rx="26" fill="#fffdf8"/>' +
      '<text x="450" y="770" text-anchor="middle" font-family="Arial, sans-serif" font-size="58" font-weight="700" fill="#10201c">PRODUCT</text>' +
      "</svg>"
  );

export const defaultProps = {
  brand_name: "OPC",
  product_name: "Your Product",
  product_image: placeholderSvg,
  headline: "A clearer way to launch",
  subheadline: "A 30-second product story built from your product image and product facts.",
  pain_headline: "Still juggling five tools to launch one product?",
  pain_detail: "The busywork is real. A launch should not start with a blank page.",
  features: [
    {title: "One clear promise", detail: "Lead with the outcome instead of a feature list."},
    {title: "A visual system", detail: "Carry one palette, one product image and one rhythm across every asset."},
    {title: "Ready to share", detail: "Poster, video, subtitles and cover are delivered together."},
  ],
  cta_headline: "Ready to see it in action?",
  cta_detail: "Learn more and try the product today.",
  cta_label: "Learn more",
  legal_note: "",
  palette: {
    bg_top: "#f8f4eb",
    bg_bottom: "#e8dfcf",
    ink: "#10201c",
    muted: "#556259",
    accent: "#c9f06b",
    accent_2: "#ff7a5c",
    card: "#fffdf8",
    tag_bg: "#10201c",
    tag_fg: "#fffdf8",
    cta_bg: "#10201c",
    cta_fg: "#c9f06b",
  },
};
