import type { OrderLineDraft } from "./LineEditors";

/** 空白采购明细行草稿，供新建采购单时重置表单。 */
export const EMPTY_ORDER_LINE: OrderLineDraft = {
  description: "",
  quantity: "",
  unit_price: "",
};
