// SPDX-License-Identifier: MIT
pragma solidity ^0.8.0;

/// @notice 未检查低级调用返回值
/// eval 预期发现：[MEDIUM] unchecked return value (SWC-104)
contract UncheckedReturn {
    address public owner;

    constructor() {
        owner = msg.sender;
    }

    // 漏洞 1：send() 返回值未检查，转账失败时静默忽略
    function payout(address payable recipient, uint256 amount) external {
        require(msg.sender == owner, "not owner");
        recipient.send(amount);   // 未检查返回值
    }

    // 漏洞 2：低级 call 返回值未检查
    function forwardCall(address target, bytes calldata data) external {
        require(msg.sender == owner, "not owner");
        target.call(data);        // 未检查返回值
    }

    receive() external payable {}
}
