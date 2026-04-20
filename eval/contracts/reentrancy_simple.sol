// SPDX-License-Identifier: MIT
pragma solidity ^0.8.0;

/// @notice 典型重入漏洞：withdraw() 先转账后更新余额
/// eval 预期发现：[HIGH] reentrancy (SWC-107)
contract ReentrancySimple {
    mapping(address => uint256) public balances;

    function deposit() external payable {
        balances[msg.sender] += msg.value;
    }

    // 漏洞：先外部调用，后更新状态 → 重入攻击
    function withdraw(uint256 amount) external {
        require(balances[msg.sender] >= amount, "insufficient");
        (bool ok, ) = msg.sender.call{value: amount}("");
        require(ok, "transfer failed");
        balances[msg.sender] -= amount;   // 状态在外部调用之后才更新
    }

    function getBalance() external view returns (uint256) {
        return address(this).balance;
    }
}
