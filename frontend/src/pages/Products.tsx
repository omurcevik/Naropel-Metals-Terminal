import { useState } from "react";
import { PageHead, Tabs } from "../components/ui";
import { ResourceList } from "../components/Resource";

export default function Products() {
  const [tab, setTab] = useState<"copper_products" | "raw_materials" | "trade_products">("copper_products");
  return (
    <>
      <PageHead title="Ürünler ve Hammaddeler" sub="Bakır ürünleri LME + prim ile, al-sat ürünleri alış fiyatı ile, granüller reçeteden fiyatlanır." />
      <Tabs value={tab} onChange={setTab} items={[["copper_products", "Bakır Ürünleri"], ["raw_materials", "Hammaddeler"], ["trade_products", "Al-Sat Ürünleri"]]} />
      <ResourceList key={tab} resource={tab} />
    </>
  );
}
