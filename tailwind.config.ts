import type { Config } from "tailwindcss";
const config: Config = {
  content: ["./app/**/*.{js,ts,jsx,tsx,mdx}", "./components/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: { extend: { colors: { espresso: "#3B2A1F", mocha: "#6F4E37", caramel: "#B08968", sand: "#D4B996", cream: "#EDE3D4", ivory: "#FFF9F0" }, boxShadow: { soft: "0 18px 60px rgba(59,42,31,.08)" } } },
  plugins: []
};
export default config;
