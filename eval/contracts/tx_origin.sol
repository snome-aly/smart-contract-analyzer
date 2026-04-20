// SPDX-License-Identifier: MIT
pragma solidity ^0.8.0;

/// @notice tx.origin 身份验证漏洞：攻击者可通过中间合约绕过检查
/// eval 预期发现：[MEDIUM] tx.origin authentication (SWC-115)
contract TxOriginAuth {
    address public owner;

    constructor() {
        owner = msg.sender;
    }

    // 漏洞：使用 tx.origin 而非 msg.sender 做权限检查
    // 攻击者部署一个恶意合约，诱骗 owner 调用它，
    // 恶意合约转发调用到此合约时 tx.origin 仍是 owner
    function transferOwnership(address newOwner) external {
        require(tx.origin == owner, "not owner");
        owner = newOwner;
    }

    function sensitiveAction() external {
        require(tx.origin == owner, "not owner");
        // 敏感操作
    }
}
