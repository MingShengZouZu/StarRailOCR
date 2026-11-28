from starrail_ocr.catalog import MaterialCatalog


def test_catalog_exact_and_fuzzy_match():
    cat = MaterialCatalog.load()
    assert len(cat.items) >= 130

    # 精确匹配
    m1 = cat.match("漫游指南")
    assert m1 is not None
    assert m1.item.item_id == "213"
    assert m1.score == 100.0

    # 包含噪声字符（如右侧详情栏多识别了副标题）
    m2 = cat.match("命运的足迹行迹材料")
    assert m2 is not None
    assert m2.item.item_id == "241"
    assert m2.score >= 95.0

    # 轻度 OCR 错字模糊匹配
    m3 = cat.match("漫游指面")
    assert m3 is not None
    assert m3.item.item_id == "213"

    # 无关垃圾文本不应误匹配
    assert cat.match("随机未知乱码ABCDEF") is None
