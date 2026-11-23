"""UI 页面实现目录。

页面与业务服务对应关系：

- ``LOGIN`` / ``REGISTER`` → ``AuthService``
- ``PLAZA`` → ``LostItemService.list_public`` / ``FoundItemService.list_public``
- ``PUBLISH_LOST`` → ``LostItemService.publish``
- ``PUBLISH_FOUND`` → ``FoundItemService.publish``
- ``MATCH_RESULTS`` → ``MatchingService.find_candidates``
- ``MY_RECORDS`` → 各服务的 ``list_own`` / ``list_mine``
- ``ADMIN`` → ``AdminService``

页面模块应保持无状态（Streamlit）或只持有视图状态（PySide6），
不得直接构造数据库连接或模型对象。
"""
